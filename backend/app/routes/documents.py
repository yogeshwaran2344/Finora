import asyncio
import io
import re
import hashlib
import uuid
from pathlib import Path
from urllib.parse import quote
import pymupdf as fitz
from PIL import Image
from cryptography.fernet import Fernet
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, Response
from sqlalchemy import select
from app.config import get_settings
from app.db import get_db
from app.deps import require_user
from app.models import Document, FinancialRecord
from app.services.intelligence import Category, Extraction, process_document, validate_extraction
from app.services.security import audit
from app.legacy_models import DocumentVersion

router = APIRouter(prefix="/documents", tags=["documents"])
MAX_BYTES = 10 * 1024 * 1024

def inspect_file(data):
    if data.startswith(b"%PDF-"):
        with fitz.open(stream=data, filetype="pdf") as pdf:
            if pdf.is_encrypted or not 1 <= len(pdf) <= 30:
                raise ValueError("Invalid PDF")
        return "application/pdf"
    with Image.open(io.BytesIO(data)) as image:
        if image.format not in ("PNG", "JPEG") or image.width * image.height > 25_000_000:
            raise ValueError("Invalid image")
        mime = "image/png" if image.format == "PNG" else "image/jpeg"
        image.verify()
        return mime

def view(doc):
    return {"id": str(doc.id), "filename": doc.filename, "category": doc.category, "status": doc.status,
            "created_at": doc.created_at, "extraction": doc.extraction}

async def owned_document(db, doc_id, user_id, lock=False):
    query = select(Document).where(Document.id == doc_id, Document.user_id == user_id)
    doc = (await db.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc

@router.post("", status_code=201)
async def upload(background: BackgroundTasks, file: UploadFile = File(...), consent: bool = Form(False),
                 category: Category = Form("other"),
                 user=Depends(require_user), db=Depends(get_db)):
    data = await file.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(413, "File must be between 1 byte and 10 MB")
    try:
        mime = await asyncio.to_thread(inspect_file, data)
    except Exception:
        raise HTTPException(400, "Upload a valid PDF, PNG or JPEG, up to 30 PDF pages") from None
    settings = get_settings()
    if consent and not (settings.openai_api_key and settings.openai_model):
        raise HTTPException(400, "AI provider is not configured")
    settings.storage_path.mkdir(parents=True, exist_ok=True)
    key = uuid.uuid4().hex + ".enc"
    path = settings.storage_path / key
    encrypted = Fernet(settings.encryption_key.encode()).encrypt(data)
    await asyncio.to_thread(path.write_bytes, encrypted)
    filename = re.sub(r"[\x00-\x1f\x7f]", "", Path((file.filename or "document").replace("\\", "/")).name)[:200] or "document"
    doc = Document(user_id=user.id, filename=filename, mime=mime, storage_key=key, category=category, status="queued")
    db.add(doc)
    try:
        await db.flush()
        db.add(DocumentVersion(document_id=doc.id, owner_id=user.id, version=1,
            sha256=hashlib.sha256(data).hexdigest(), storage_key=key, mime=mime))
        audit(db, user.id, "document.uploaded", doc.id)
        await db.commit()
    except Exception:
        await asyncio.to_thread(path.unlink, missing_ok=True)
        raise
    background.add_task(process_document, doc.id, consent)
    return view(doc)

@router.get("")
async def history(user=Depends(require_user), db=Depends(get_db)):
    docs = (await db.execute(select(Document).where(Document.user_id == user.id).order_by(Document.created_at.desc()))).scalars().all()
    return [view(d) for d in docs]

@router.get("/{doc_id}")
async def get_document(doc_id: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    return view(await owned_document(db, doc_id, user.id))

@router.get("/{doc_id}/download")
async def download(doc_id: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    doc = await owned_document(db, doc_id, user.id)
    rows = await ensure_versions(db, doc)
    v = rows[-1]
    settings = get_settings()
    encrypted = await asyncio.to_thread((settings.storage_path / v.storage_key).read_bytes)
    data = Fernet(settings.encryption_key.encode()).decrypt(encrypted)
    if hashlib.sha256(data).hexdigest() != v.sha256:
        raise HTTPException(409, "Document integrity check failed")
    audit(db, user.id, "document.downloaded", doc.id)
    await db.commit()
    return Response(data, media_type=doc.mime, headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(doc.filename),
                    "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

@router.post("/{doc_id}/extract", status_code=202)
async def retry(doc_id: uuid.UUID, background: BackgroundTasks, consent: bool = Form(False),
                user=Depends(require_user), db=Depends(get_db)):
    doc = await owned_document(db, doc_id, user.id, lock=True)
    settings = get_settings()
    if not consent or not settings.openai_api_key or not settings.openai_model:
        raise HTTPException(400, "Explicit consent and a configured AI provider are required")
    if doc.status in ("queued", "processing", "needs_review", "user_reviewed"):
        raise HTTPException(409, "Document is already being processed or reviewed")
    await ensure_versions(db, doc)
    doc.status = "queued"
    await db.commit()
    background.add_task(process_document, doc.id, True)
    return view(doc)

@router.patch("/{doc_id}/review")
async def review(doc_id: uuid.UUID, body: Extraction, user=Depends(require_user), db=Depends(get_db)):
    doc = await owned_document(db, doc_id, user.id, lock=True)
    if doc.status != "needs_review" or not doc.extraction:
        raise HTTPException(409, "No extraction is available for review")
    settings = get_settings()
    encrypted = await asyncio.to_thread((settings.storage_path / doc.storage_key).read_bytes)
    original = Fernet(settings.encryption_key.encode()).decrypt(encrypted)
    if doc.mime == "application/pdf":
        with fitz.open(stream=original, filetype="pdf") as pdf:
            pages = len(pdf)
    else:
        pages = 1
    try:
        result = validate_extraction(body.model_dump(), pages, require_confidence=False)
    except ValueError:
        raise HTTPException(400, "Invalid review fields or page references") from None
    original_fields = {f["key"]: f for f in doc.extraction.get("fields", [])}
    for field in result.fields:
        old = original_fields.get(field.key, {})
        unchanged = field.value == old.get("value") and field.page == old.get("page")
        field.confidence = old.get("confidence") if unchanged else None
        field.text_match = old.get("text_match") if unchanged else None
    # Keep original AI output alongside the user's corrections.
    doc.extraction = {"original": doc.extraction, "reviewed": result.model_dump()}
    doc.category, doc.status = result.category, "user_reviewed"
    versions = await ensure_versions(db, doc)
    versions[-1].status = doc.status
    audit(db, user.id, "document.reviewed", doc.id)
    await db.commit()
    return view(doc)

@router.delete("/{doc_id}")
async def remove(doc_id: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    doc = await owned_document(db, doc_id, user.id, lock=True)
    if doc.status in ("queued", "processing"):
        raise HTTPException(409, "Wait for processing to finish before deleting this document")
    versions = (await db.execute(select(DocumentVersion).where(DocumentVersion.document_id == doc.id))).scalars().all()
    keys = {doc.storage_key, *(v.storage_key for v in versions)}
    await db.delete(doc)
    audit(db, user.id, "document.deleted", doc.id)
    await db.commit()
    for key in keys:
        await asyncio.to_thread((get_settings().storage_path / key).unlink, missing_ok=True)
    return {"message": "Document deleted"}

async def ensure_versions(db, doc):
    rows = (await db.execute(select(DocumentVersion).where(DocumentVersion.document_id == doc.id)
                              .order_by(DocumentVersion.version))).scalars().all()
    if not rows:
        settings = get_settings()
        data = Fernet(settings.encryption_key.encode()).decrypt(
            await asyncio.to_thread((settings.storage_path / doc.storage_key).read_bytes))
        v = DocumentVersion(document_id=doc.id, owner_id=doc.user_id, version=1,
            sha256=hashlib.sha256(data).hexdigest(), storage_key=doc.storage_key, mime=doc.mime,
            source="legacy_upload", status=doc.status, created_at=doc.created_at)
        db.add(v)
        await db.flush()
        return [v]
    return rows

@router.get("/{doc_id}/versions")
async def versions(doc_id: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    doc = await owned_document(db, doc_id, user.id)
    rows = await ensure_versions(db, doc)
    result = [{"version": v.version, "sha256": v.sha256, "source": v.source,
               "status": v.status, "created_at": v.created_at, "owner_id": str(v.owner_id)} for v in rows]
    await db.commit()
    return result

@router.post("/{doc_id}/versions", status_code=201)
async def new_version(doc_id: uuid.UUID, file: UploadFile = File(...), user=Depends(require_user), db=Depends(get_db)):
    doc = (await db.execute(select(Document).where(Document.id == doc_id,
           Document.user_id == user.id).with_for_update())).scalar_one_or_none()
    if not doc:
        raise HTTPException(404, "Document not found")
    if doc.status in ("queued", "processing"):
        raise HTTPException(409, "Wait for document processing to finish")
    data = await file.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(413, "File must be between 1 byte and 10 MB")
    try:
        mime = await asyncio.to_thread(inspect_file, data)
    except Exception:
        raise HTTPException(400, "Invalid PDF or image") from None
    rows = await ensure_versions(db, doc)
    settings = get_settings()
    key = uuid.uuid4().hex + ".enc"
    path = settings.storage_path / key
    await asyncio.to_thread(path.write_bytes, Fernet(settings.encryption_key.encode()).encrypt(data))
    version = rows[-1].version + 1
    db.add(DocumentVersion(document_id=doc.id, owner_id=user.id, version=version,
        sha256=hashlib.sha256(data).hexdigest(), storage_key=key, mime=mime, source="user_revision"))
    doc.storage_key, doc.mime, doc.extraction, doc.status = key, mime, None, "awaiting_extraction"
    from app.continuity_models import Contact
    from app.services.continuity import log, notify
    contacts = (await db.execute(select(Contact).where(Contact.owner_id == user.id).with_for_update())).scalars()
    for contact in contacts:
        if str(doc.id) in (contact.policy or {}).get("document_ids", []):
            contact.version += 1
            log(db, user.id, user.id, "permission.document_version_revoked", contact_id=str(contact.id))
            notify(db, user.id, "Document changed. Existing emergency grants for this contact were revoked.")
    audit(db, user.id, "document.version_created", doc.id)
    try:
        await db.commit()
    except Exception:
        await asyncio.to_thread(path.unlink, missing_ok=True)
        raise
    return {"version": version}

@router.get("/{doc_id}/versions/{version}/download")
async def version_download(doc_id: uuid.UUID, version: int, user=Depends(require_user), db=Depends(get_db)):
    doc = await owned_document(db, doc_id, user.id)
    rows = await ensure_versions(db, doc)
    v = next((x for x in rows if x.version == version), None)
    if not v:
        raise HTTPException(404, "Version not found")
    settings = get_settings()
    data = Fernet(settings.encryption_key.encode()).decrypt(
        await asyncio.to_thread((settings.storage_path / v.storage_key).read_bytes))
    if hashlib.sha256(data).hexdigest() != v.sha256:
        raise HTTPException(409, "Document integrity check failed")
    audit(db, user.id, "document.version_downloaded", v.id)
    await db.commit()
    return Response(data, media_type=v.mime, headers={"Content-Disposition": "attachment", "Cache-Control": "no-store"})

@router.get("/{doc_id}/versions/id/{version_id}/download")
async def source_version_download(doc_id: uuid.UUID, version_id: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    doc = await owned_document(db, doc_id, user.id)
    version = (await db.execute(select(DocumentVersion).where(DocumentVersion.id == version_id,
        DocumentVersion.document_id == doc.id, DocumentVersion.owner_id == user.id))).scalar_one_or_none()
    if not version:
        raise HTTPException(404, "Source version unavailable")
    settings = get_settings()
    data = Fernet(settings.encryption_key.encode()).decrypt(
        await asyncio.to_thread((settings.storage_path / version.storage_key).read_bytes))
    if hashlib.sha256(data).hexdigest() != version.sha256:
        raise HTTPException(409, "Document integrity check failed")
    audit(db, user.id, "document.version_downloaded", version.id)
    await db.commit()
    return Response(data, media_type=version.mime, headers={"Content-Disposition": "attachment", "Cache-Control": "no-store"})

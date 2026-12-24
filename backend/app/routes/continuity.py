import asyncio
import io
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal
import qrcode
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field, ConfigDict, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.db import get_db
from app.deps import require_user
from app.models import User, Document, now
from app.continuity_models import Contact, EmergencyCode, AccessRequest, AccessAudit, Notice, Obligation
from app.services.security import digest, encrypt, decrypt, send_mail_sync
from app.services.continuity import CATEGORIES, eligible, log, notify, reauthenticate, qr_active
from app.routes.records import owned_record
from app.models import FinancialRecord
from app.services.security import limit
from app.config import get_settings

router = APIRouter(prefix="/continuity", tags=["continuity"])

async def send_invite(email, token):
    try:
        await asyncio.to_thread(send_mail_sync, email, "FINORA invitation",
            get_settings().app_public_url.rstrip("/") + "/invite#token=" + token)
        return True
    except Exception:
        return False

class Proof(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    code: str | None = Field(default=None, pattern=r"^[0-9]{6}$")

class NewContact(Proof):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    phone: str = Field(pattern=r"^\+[1-9][0-9]{7,14}$")
    relationship: str = Field(min_length=2, max_length=60)

class Policy(Proof):
    categories: list[str] = Field(default_factory=list, max_length=7)
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    obligation_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    minutes: int = Field(default=60, ge=1, le=1440)
    expires_at: datetime | None = None
    emergency_only: bool = True
    active: bool = True

    @field_validator("categories")
    @classmethod
    def valid_categories(cls, values):
        if not set(values) <= CATEGORIES:
            raise ValueError("Unknown category")
        return sorted(set(values))

    @field_validator("expires_at")
    @classmethod
    def aware(cls, value):
        if value and value.tzinfo is None:
            raise ValueError("Timezone required")
        return value.astimezone(timezone.utc) if value else None

def contact_view(c):
    return {"id": str(c.id), "name": c.name, "email": c.email, "phone": c.phone,
            "relationship": c.relationship, "accepted": bool(c.member_id), "active": c.active,
            "policy": c.policy, "version": c.version}

async def owned_contact(db, cid, owner):
    c = (await db.execute(select(Contact).where(Contact.id == cid, Contact.owner_id == owner).with_for_update())).scalar_one_or_none()
    if not c:
        raise HTTPException(404, "Contact not found")
    return c

@router.get("/contacts")
async def contacts(user=Depends(require_user), db=Depends(get_db)):
    return [contact_view(c) for c in (await db.execute(select(Contact).where(Contact.owner_id == user.id))).scalars()]

@router.post("/contacts", status_code=201)
async def invite(body: NewContact, request: Request, user=Depends(require_user), db=Depends(get_db)):
    await reauthenticate(db, request, user, body.password, body.code)
    email = str(body.email).lower()
    if email == user.email:
        raise HTTPException(400, "Choose a different account")
    token = secrets.token_urlsafe(48)
    c = Contact(owner_id=user.id, name=body.name, email=email, phone=body.phone, relationship=body.relationship,
                invite_digest=digest(token), invite_expires=now()+timedelta(days=7),
                policy={"categories": [], "minutes": 60, "emergency_only": True})
    db.add(c)
    log(db, user.id, user.id, "contact.invited", email=email)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Contact already exists") from None
    sent = await send_invite(email, token)
    return {**contact_view(c), "email_sent": sent}

class Accept(BaseModel):
    token: str = Field(min_length=20, max_length=128)

@router.post("/accept")
async def accept(body: Accept, request: Request, user=Depends(require_user), db=Depends(get_db)):
    await limit(db, request, "contact-accept", str(user.id), 20)
    c = (await db.execute(select(Contact).where(Contact.invite_digest == digest(body.token),
        Contact.invite_expires > now(), Contact.email == user.email, Contact.active.is_(True)).with_for_update())).scalar_one_or_none()
    if not c or c.owner_id == user.id:
        raise HTTPException(404, "Invitation unavailable for this account")
    c.member_id, c.invite_digest, c.invite_expires = user.id, None, None
    log(db, c.owner_id, user.id, "contact.accepted", contact_id=str(c.id))
    notify(db, c.owner_id, "A trusted contact accepted their invitation.")
    await db.commit()
    return {"message": "Invitation accepted. The owner controls all permissions."}

@router.post("/contacts/{cid}/resend")
async def resend(cid: uuid.UUID, body: Proof, request: Request, user=Depends(require_user), db=Depends(get_db)):
    await reauthenticate(db, request, user, body.password, body.code)
    c = await owned_contact(db, cid, user.id)
    if c.member_id or not c.active:
        raise HTTPException(409, "Invitation unavailable")
    token = secrets.token_urlsafe(48)
    c.invite_digest, c.invite_expires = digest(token), now()+timedelta(days=7)
    log(db, user.id, user.id, "contact.reinvited", contact_id=str(cid))
    await db.commit()
    return {"email_sent": await send_invite(c.email, token)}

@router.put("/contacts/{cid}/policy")
async def policy(cid: uuid.UUID, body: Policy, request: Request, user=Depends(require_user), db=Depends(get_db)):
    await reauthenticate(db, request, user, body.password, body.code)
    c = await owned_contact(db, cid, user.id)
    for model, ids, owner_col in ((Document, body.document_ids, Document.user_id),
                                  (Obligation, body.obligation_ids, Obligation.owner_id)):
        if ids:
            found = set((await db.execute(select(model.id).where(owner_col == user.id, model.id.in_(ids)))).scalars())
            if found != set(ids):
                raise HTTPException(404, "Selected item not found")
    c.policy = {"categories": body.categories, "document_ids": list(map(str, body.document_ids)),
        "obligation_ids": list(map(str, body.obligation_ids)), "minutes": body.minutes,
        "expires_at": body.expires_at.isoformat() if body.expires_at else None,
        "emergency_only": body.emergency_only, "active": body.active}
    c.active = body.active
    c.version += 1
    if not c.active and c.member_id:
        from app.legacy_models import LegacyGrant
        grants = (await db.execute(select(LegacyGrant).where(LegacyGrant.owner_id == user.id,
            (LegacyGrant.requester_id == c.member_id) | (LegacyGrant.reviewer_id == c.member_id),
            LegacyGrant.active.is_(True)).with_for_update())).scalars()
        for g in grants:
            g.active = False
            g.revision += 1
            log(db, user.id, user.id, "legacy.permission_revoked", request_id=str(g.id))
    log(db, user.id, user.id, "permission.changed", contact_id=str(cid), policy=c.policy, version=c.version)
    notify(db, user.id, "Trusted contact permissions changed. Existing access was revoked.")
    await db.commit()
    return contact_view(c)

@router.post("/qr")
async def qr(body: Proof, request: Request, user=Depends(require_user), db=Depends(get_db)):
    await reauthenticate(db, request, user, body.password, body.code)
    row = await db.get(EmergencyCode, user.id, with_for_update=True)
    token = secrets.token_urlsafe(32)
    if not row:
        row = EmergencyCode(owner_id=user.id, generation=1)
        db.add(row)
    else:
        row.generation += 1
    row.digest, row.encrypted = digest(token), encrypt(token)
    row.expires_at = now() + timedelta(days=90)
    log(db, user.id, user.id, "qr.regenerated")
    await db.commit()
    return {"message": "QR generated. Previous codes and sessions are invalid."}

@router.delete("/qr")
async def revoke_qr(user=Depends(require_user), db=Depends(get_db)):
    row = await db.get(EmergencyCode, user.id, with_for_update=True)
    if row:
        row.digest, row.encrypted, row.expires_at = None, None, None
        row.generation += 1
        log(db, user.id, user.id, "qr.revoked")
        notify(db, user.id, "Emergency QR revoked.")
        await db.commit()
    return {"message": "QR revoked"}

@router.get("/qr/status")
async def qr_status(user=Depends(require_user), db=Depends(get_db)):
    row = await db.get(EmergencyCode, user.id)
    return {"active": qr_active(row), "expires_at": row.expires_at if row and row.digest else None}

@router.get("/qr/image")
async def qr_image(user=Depends(require_user), db=Depends(get_db)):
    row = await db.get(EmergencyCode, user.id)
    if not qr_active(row) or not row.encrypted:
        raise HTTPException(404, "No active QR")
    url = get_settings().app_public_url.rstrip("/") + "/emergency-request#code=" + decrypt(row.encrypted)
    image = qrcode.make(url)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    log(db, user.id, user.id, "qr.downloaded")
    await db.commit()
    return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})

@router.get("/qr/link")
async def qr_link(user=Depends(require_user), db=Depends(get_db)):
    row = await db.get(EmergencyCode, user.id)
    if not qr_active(row) or not row.encrypted:
        raise HTTPException(404, "No active QR")
    log(db, user.id, user.id, "qr.link_viewed")
    await db.commit()
    return {"url": get_settings().app_public_url.rstrip("/") + "/emergency-request#code=" + decrypt(row.encrypted)}

class RequestBody(BaseModel):
    code: str = Field(min_length=20, max_length=128)
    categories: list[str] = Field(min_length=1, max_length=7)
    minutes: int = Field(ge=1, le=1440)
    simulated_evidence: bool = False

def request_view(r):
    status = "expired" if r.status == "approved" and r.expires_at and r.expires_at <= now() else r.status
    return {"id": str(r.id), "owner_id": str(r.owner_id), "contact_id": str(r.contact_id), "categories": r.categories, "status": status,
            "minutes": r.minutes, "expires_at": r.expires_at, "created_at": r.created_at,
            "evidence": r.evidence, "requester_id": str(r.requester_id)}

@router.post("/requests", status_code=201)
async def request_access(body: RequestBody, request: Request, user=Depends(require_user), db=Depends(get_db)):
    await limit(db, request, "emergency-request", str(user.id), 20)
    qr = (await db.execute(select(EmergencyCode).where(EmergencyCode.digest == digest(body.code)).with_for_update())).scalar_one_or_none()
    c = None if not qr_active(qr) else (await db.execute(select(Contact).where(Contact.owner_id == qr.owner_id,
        Contact.member_id == user.id).with_for_update())).scalar_one_or_none()
    if not c or not eligible(c, user, body.categories, body.minutes):
        raise HTTPException(404, "Request unavailable or outside your permissions")
    r = AccessRequest(owner_id=c.owner_id, contact_id=c.id, requester_id=user.id,
        categories=sorted(set(body.categories)), minutes=body.minutes, evidence=body.simulated_evidence,
        status="pending_verification" if body.simulated_evidence else "additional_evidence",
        policy_version=c.version, qr_generation=qr.generation)
    db.add(r)
    await db.flush()
    log(db, c.owner_id, user.id, "access.requested", request_id=str(r.id), categories=r.categories, minutes=r.minutes)
    notify(db, c.owner_id, "A trusted contact requested emergency access.")
    await db.commit()
    return request_view(r)

@router.get("/memberships")
async def memberships(user=Depends(require_user), db=Depends(get_db)):
    rows = (await db.execute(select(Contact).where(Contact.member_id == user.id, Contact.active.is_(True)))).scalars()
    return [{"id": str(c.id), "categories": c.policy.get("categories", [])} for c in rows
            if not c.policy.get("emergency_only", True)]

class RegularRequest(BaseModel):
    contact_id: uuid.UUID
    categories: list[str] = Field(min_length=1, max_length=7)
    minutes: int = Field(ge=1, le=1440)

@router.post("/regular-requests", status_code=201)
async def regular_request(body: RegularRequest, request: Request, user=Depends(require_user), db=Depends(get_db)):
    await limit(db, request, "regular-request", str(user.id), 20)
    c = (await db.execute(select(Contact).where(Contact.id == body.contact_id,
        Contact.member_id == user.id).with_for_update())).scalar_one_or_none()
    if not c or c.policy.get("emergency_only", True) or not eligible(c, user, body.categories, body.minutes):
        raise HTTPException(404, "Request unavailable")
    r = AccessRequest(owner_id=c.owner_id, contact_id=c.id, requester_id=user.id,
        categories=sorted(set(body.categories)), minutes=body.minutes, evidence=True,
        status="pending_verification", policy_version=c.version, qr_generation=0)
    db.add(r)
    await db.flush()
    log(db, c.owner_id, user.id, "access.requested", request_id=str(r.id), categories=r.categories, minutes=r.minutes)
    notify(db, c.owner_id, "A trusted contact requested access.")
    await db.commit()
    return request_view(r)

@router.get("/requests")
async def requests(user=Depends(require_user), db=Depends(get_db)):
    rows = (await db.execute(select(AccessRequest).where((AccessRequest.owner_id == user.id) |
        (AccessRequest.requester_id == user.id)).order_by(AccessRequest.created_at.desc()))).scalars().all()
    result = []
    for r in rows:
        c = await db.get(Contact, r.contact_id)
        result.append({**request_view(r), "contact_name": c.name, "relationship": c.relationship,
                       "contact_email": c.email})
    return result

class Decision(Proof):
    decision: Literal["approved", "rejected", "additional_evidence", "revoked"]

@router.post("/requests/{rid}/decision")
async def decide(rid: uuid.UUID, body: Decision, request: Request, user=Depends(require_user), db=Depends(get_db)):
    await reauthenticate(db, request, user, body.password, body.code)
    r = (await db.execute(select(AccessRequest).where(AccessRequest.id == rid,
        AccessRequest.owner_id == user.id).with_for_update())).scalar_one_or_none()
    if not r:
        raise HTTPException(404, "Request not found")
    qr = await db.get(EmergencyCode, user.id, with_for_update=True)
    c = await owned_contact(db, r.contact_id, user.id)
    requester = await db.get(User, r.requester_id)
    if body.decision == "approved":
        code_ok = (bool(qr_active(qr) and qr.generation == r.qr_generation) if r.qr_generation
                   else not c.policy.get("emergency_only", True))
        if r.status != "pending_verification" or not r.evidence or not code_ok or c.version != r.policy_version or not requester or not eligible(c, requester, r.categories, r.minutes):
            raise HTTPException(409, "Request no longer eligible for approval")
        expiry = now()+timedelta(minutes=r.minutes)
        if c.policy.get("expires_at"):
            expiry = min(expiry, datetime.fromisoformat(c.policy["expires_at"]))
        r.expires_at = expiry
        from app.services.provenance import emergency_digest
        r.scope_digest, r.scope_record_ids = await emergency_digest(db, c, r.categories, capture=True)
    elif body.decision == "additional_evidence":
        if r.status not in ("pending_verification", "additional_evidence"):
            raise HTTPException(409, "Request already decided")
        r.evidence = False
    r.status = body.decision
    log(db, user.id, user.id, "access."+body.decision, request_id=str(r.id), requester=str(r.requester_id),
        categories=r.categories, minutes=r.minutes, expires_at=r.expires_at.isoformat() if r.expires_at else None)
    notify(db, user.id, "Emergency access decision recorded: "+body.decision)
    notify(db, r.requester_id, "Your emergency access request was "+body.decision+".")
    await db.commit()
    return request_view(r)

@router.post("/requests/{rid}/evidence")
async def evidence(rid: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    r = (await db.execute(select(AccessRequest).where(AccessRequest.id == rid,
        AccessRequest.requester_id == user.id).with_for_update())).scalar_one_or_none()
    if not r or r.status != "additional_evidence":
        raise HTTPException(404, "Request unavailable")
    r.evidence, r.status = True, "pending_verification"
    log(db, r.owner_id, user.id, "access.simulated_evidence", request_id=str(r.id))
    notify(db, r.owner_id, "Simulated emergency evidence was submitted for review.")
    await db.commit()
    return request_view(r)

async def authorized(db, rid, user):
    r = (await db.execute(select(AccessRequest).where(AccessRequest.id == rid,
        AccessRequest.requester_id == user.id).with_for_update())).scalar_one_or_none()
    if not r:
        raise HTTPException(404, "Access unavailable")
    qr = await db.get(EmergencyCode, r.owner_id, with_for_update=True)
    c = (await db.execute(select(Contact).where(Contact.id == r.contact_id).with_for_update())).scalar_one_or_none()
    code_ok = (bool(qr_active(qr) and qr.generation == r.qr_generation) if r.qr_generation
               else bool(c and not c.policy.get("emergency_only", True)))
    if (not c or not code_ok or c.version != r.policy_version
        or r.status != "approved" or not r.expires_at or r.expires_at <= now()
        or not r.scope_digest or not eligible(c, user, r.categories, r.minutes)):
        log(db, r.owner_id, user.id, "access.denied", request_id=str(r.id))
        await db.commit()
        raise HTTPException(403, "Access expired or revoked")
    from app.services.provenance import emergency_digest
    if await emergency_digest(db, c, r.categories) != r.scope_digest:
        log(db, r.owner_id, user.id, "access.scope_changed", request_id=str(r.id))
        await db.commit()
        raise HTTPException(403, "Shared information changed. Request fresh approval.")
    return r, c

@router.get("/requests/{rid}/disclosure")
async def disclosure(rid: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    from app.routes.records import ASSETS, LIABILITIES, INSURANCE
    r, c = await authorized(db, rid, user)
    records = (await db.execute(select(FinancialRecord).where(FinancialRecord.user_id == r.owner_id,
        FinancialRecord.id.in_([uuid.UUID(x) for x in (r.scope_record_ids or [])])))).scalars().all()
    result = {}
    disclosed_ids = {}
    for category in r.categories:
        if category in ("insurance", "loans", "investments"):
            types = INSURANCE if category == "insurance" else LIABILITIES if category == "loans" else {"investment", "mutual_fund", "other_investment", "fixed_deposit"}
            selected = [x for x in records if x.category in types and x.details.get("active", True)]
            disclosed_ids[category] = [str(x.id) for x in selected]
            result[category] = [{"name": x.name, "category": x.category, "amount": x.amount, "currency": x.currency}
                                for x in selected]
        elif category == "assets":
            from decimal import Decimal
            totals = {}
            incomplete = set()
            for x in records:
                if x.category in ASSETS and x.details.get("active", True):
                    if x.amount is None:
                        incomplete.add(x.currency)
                    totals[x.currency] = totals.get(x.currency, Decimal(0)) + Decimal(x.amount or "0")
            result[category] = {k: None if k in incomplete else str(v) for k, v in totals.items()}
        elif category == "obligations":
            ids = [uuid.UUID(x) for x in c.policy.get("obligation_ids", [])]
            rows = (await db.execute(select(Obligation).where(Obligation.owner_id == r.owner_id, Obligation.id.in_(ids)))).scalars().all()
            disclosed_ids[category] = [str(x.id) for x in rows]
            result[category] = [{"name": x.name, "category": x.category, "due": x.due, "amount": x.amount,
                                 "currency": x.currency} for x in rows]
        elif category in ("documents", "emergency_documents"):
            ids = [uuid.UUID(x) for x in c.policy.get("document_ids", [])]
            rows = (await db.execute(select(Document).where(Document.user_id == r.owner_id, Document.id.in_(ids)))).scalars().all()
            disclosed_ids[category] = [str(x.id) for x in rows]
            result[category] = [{"id": str(x.id), "filename": x.filename, "category": x.category} for x in rows]
    log(db, r.owner_id, user.id, "access.disclosed", request_id=str(r.id), categories=r.categories,
        counts={k: len(v) for k, v in result.items()}, item_ids=disclosed_ids)
    await db.commit()
    return result

@router.get("/requests/{rid}/documents/{did}")
async def shared_document(rid: uuid.UUID, did: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    from cryptography.fernet import Fernet
    from app.routes.documents import ensure_versions
    import hashlib
    r, c = await authorized(db, rid, user)
    if not set(r.categories) & {"documents", "emergency_documents"} or str(did) not in c.policy.get("document_ids", []):
        raise HTTPException(404, "Document unavailable")
    doc = (await db.execute(select(Document).where(Document.id == did, Document.user_id == r.owner_id))).scalar_one_or_none()
    if not doc:
        raise HTTPException(404, "Document unavailable")
    version = (await ensure_versions(db, doc))[-1]
    settings = get_settings()
    data = Fernet(settings.encryption_key.encode()).decrypt(await asyncio.to_thread((settings.storage_path / version.storage_key).read_bytes))
    if hashlib.sha256(data).hexdigest() != version.sha256:
        raise HTTPException(409, "Document integrity check failed")
    log(db, r.owner_id, user.id, "access.document_viewed", request_id=str(r.id), document_id=str(did))
    await db.commit()
    return Response(data, media_type=doc.mime, headers={"Cache-Control": "no-store", "Content-Disposition": "inline",
        "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})

@router.get("/activity")
async def activity(user=Depends(require_user), db=Depends(get_db)):
    rows = (await db.execute(select(AccessAudit).where(AccessAudit.owner_id == user.id)
        .order_by(AccessAudit.created_at.desc()).limit(200))).scalars()
    return [{"action": x.action, "actor_id": str(x.actor_id), "details": x.details, "created_at": x.created_at} for x in rows]

@router.get("/notifications")
async def notifications(user=Depends(require_user), db=Depends(get_db)):
    from app.services.obligations import deliver
    await deliver(db, user.id)
    rows = (await db.execute(select(Notice).where(Notice.user_id == user.id).order_by(Notice.created_at.desc()).limit(100))).scalars()
    return [{"message": n.message, "created_at": n.created_at} for n in rows]

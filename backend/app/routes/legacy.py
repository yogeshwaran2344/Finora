import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from cryptography.fernet import Fernet
from app.db import get_db
from app.deps import require_user
from app.models import User, FinancialRecord, Document, now
from app.continuity_models import Contact, Obligation, Notice
from app.legacy_models import LegacyGrant, LegacyCase, CaseTask, DocumentVersion, SecurityEvent, InstitutionContact
from app.services.continuity import reauthenticate, log, notify
from app.routes.continuity import Proof
from app.routes.documents import owned_document, ensure_versions
from app.config import get_settings

router = APIRouter(prefix="/legacy", tags=["long-term continuity"])

class InstitutionInput(BaseModel):
    record_id: uuid.UUID
    name: str = Field(min_length=2, max_length=160)
    website: str = Field(pattern=r"^https://[^\s]+$", max_length=500)
    phone: str = Field(default="", max_length=40)

@router.post("/institutions", status_code=201)
async def institution(body: InstitutionInput, user=Depends(require_user), db=Depends(get_db)):
    r = (await db.execute(select(FinancialRecord).where(FinancialRecord.id == body.record_id,
        FinancialRecord.user_id == user.id))).scalar_one_or_none()
    if not r:
        raise HTTPException(404, "Record unavailable")
    row = InstitutionContact(owner_id=user.id, **body.model_dump())
    db.add(row)
    log(db, user.id, user.id, "legacy.institution_entered", record_id=str(r.id))
    await db.commit()
    return {"id": str(row.id)}

@router.get("/institutions")
async def institutions(user=Depends(require_user), db=Depends(get_db)):
    rows = (await db.execute(select(InstitutionContact).where(InstitutionContact.owner_id == user.id))).scalars()
    return [{"id": str(r.id), "record_id": str(r.record_id), "name": r.name,
             "website": r.website, "phone": r.phone, "label": "User entered, unverified"} for r in rows]

@router.delete("/institutions/{iid}")
async def remove_institution(iid: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    row = (await db.execute(select(InstitutionContact).where(InstitutionContact.id == iid,
        InstitutionContact.owner_id == user.id))).scalar_one_or_none()
    if not row:
        raise HTTPException(404, "Contact unavailable")
    await db.delete(row)
    log(db, user.id, user.id, "legacy.institution_removed")
    await db.commit()
    return {"message": "Removed"}
Scope = Literal["records", "documents", "obligations"]

class GrantInput(Proof):
    requester_contact: uuid.UUID
    reviewer_contact: uuid.UUID | None = None
    record_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    obligation_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    expires_at: datetime

    @field_validator("expires_at")
    @classmethod
    def timezone_required(cls, v):
        if not v.tzinfo:
            raise ValueError("Timezone required")
        return v.astimezone(timezone.utc)

async def member(db, cid, owner):
    c = (await db.execute(select(Contact).where(Contact.id == cid, Contact.owner_id == owner,
         Contact.active.is_(True)))).scalar_one_or_none()
    if not c or not c.member_id:
        raise HTTPException(404, "Verified contact required")
    u = await db.get(User, c.member_id)
    if not u or not u.verified:
        raise HTTPException(404, "Verified contact required")
    return u.id

@router.post("/grants", status_code=201)
async def grant(body: GrantInput, request: Request, user=Depends(require_user), db=Depends(get_db)):
    await reauthenticate(db, request, user, body.password, body.code)
    requester = await member(db, body.requester_contact, user.id)
    reviewer = await member(db, body.reviewer_contact, user.id) if body.reviewer_contact else user.id
    if reviewer == requester or not now() < body.expires_at <= now()+timedelta(days=365):
        raise HTTPException(400, "Choose a separate reviewer and an expiry within one year")
    scope = {}
    for key, model, col, ids in [("records", FinancialRecord, FinancialRecord.user_id, body.record_ids),
          ("documents", Document, Document.user_id, body.document_ids),
          ("obligations", Obligation, Obligation.owner_id, body.obligation_ids)]:
        found = set((await db.execute(select(model.id).where(col == user.id, model.id.in_(ids)))).scalars())
        if found != set(ids):
            raise HTTPException(404, "Selected item unavailable")
        scope[key] = sorted(map(str, found))
    scope["document_versions"] = {}
    for did in body.document_ids:
        doc = await owned_document(db, did, user.id, lock=True)
        versions = await ensure_versions(db, doc)
        scope["document_versions"][str(did)] = str(versions[-1].id)
    from app.services.provenance import selected_digest
    scope["selected_digest"] = await selected_digest(db, user.id, body.record_ids, body.obligation_ids)
    g = LegacyGrant(owner_id=user.id, requester_id=requester, reviewer_id=reviewer,
                    scope=scope, expires_at=body.expires_at)
    db.add(g)
    await db.flush()
    log(db, user.id, user.id, "legacy.permission_granted", grant_id=str(g.id))
    notify(db, user.id, "Long-term continuity permission created.")
    await db.commit()
    return {"id": str(g.id)}

@router.get("/grants")
async def grants(user=Depends(require_user), db=Depends(get_db)):
    rows = (await db.execute(select(LegacyGrant).where((LegacyGrant.owner_id == user.id) |
        (LegacyGrant.requester_id == user.id) | (LegacyGrant.reviewer_id == user.id)))).scalars()
    return [{"id": str(g.id), "owner_id": str(g.owner_id), "requester_id": str(g.requester_id),
        "reviewer_id": str(g.reviewer_id), "active": g.active, "expires_at": g.expires_at,
        "scope": g.scope if g.owner_id == user.id else None} for g in rows]

@router.delete("/grants/{gid}")
async def revoke(gid: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    g = (await db.execute(select(LegacyGrant).where(LegacyGrant.id == gid,
        LegacyGrant.owner_id == user.id).with_for_update())).scalar_one_or_none()
    if not g:
        raise HTTPException(404, "Grant not found")
    g.active = False
    g.revision += 1
    log(db, user.id, user.id, "legacy.permission_revoked", grant_id=str(g.id))
    notify(db, user.id, "Long-term continuity permission revoked.")
    await db.commit()
    return {"message": "Revoked"}

class CaseInput(BaseModel):
    grant_id: uuid.UUID
    event: Literal["death_reported", "permanent_incapacity_reported"]
    statement: str = Field(min_length=10, max_length=2000)
    evidence_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)
    relationship: str = Field(min_length=2, max_length=100)

async def live_grant(db, gid):
    g = (await db.execute(select(LegacyGrant).where(LegacyGrant.id == gid).with_for_update()
        .execution_options(populate_existing=True))).scalar_one_or_none()
    if not g or not g.active or g.expires_at <= now():
        raise HTTPException(403, "Continuity authorization unavailable")
    participants = {g.requester_id, g.reviewer_id} - {g.owner_id}
    active = set((await db.execute(select(Contact.member_id).where(Contact.owner_id == g.owner_id,
        Contact.active.is_(True), Contact.member_id.in_(participants)))).scalars())
    if active != participants:
        raise HTTPException(403, "Continuity authorization unavailable")
    from app.services.provenance import selected_digest
    scope = g.scope or {}
    if not scope.get("selected_digest") or await selected_digest(db, g.owner_id,
        [uuid.UUID(x) for x in scope.get("records", [])],
        [uuid.UUID(x) for x in scope.get("obligations", [])]) != scope["selected_digest"]:
        raise HTTPException(403, "Selected information changed. Create a new authorization.")
    return g

async def evidence_versions(db, ids, uid):
    result = []
    for did in set(ids):
        doc = await owned_document(db, did, uid)
        versions = await ensure_versions(db, doc)
        result.append(str(versions[-1].id))
    return result

@router.post("/cases", status_code=201)
async def initiate(body: CaseInput, user=Depends(require_user), db=Depends(get_db)):
    g = await live_grant(db, body.grant_id)
    if g.requester_id != user.id:
        raise HTTPException(403, "Not authorized to initiate")
    versions = await evidence_versions(db, body.evidence_ids, user.id)
    case = LegacyCase(grant_id=g.id, owner_id=g.owner_id, requester_id=user.id, reviewer_id=g.reviewer_id,
        grant_revision=g.revision, event=body.event, statement=body.relationship + "\n" + body.statement,
        evidence_ids=versions, status="pending_review", expires_at=g.expires_at)
    db.add(case)
    await db.flush()
    log(db, g.owner_id, user.id, "legacy.case_initiated", request_id=str(case.id))
    notify(db, g.reviewer_id, "A long-term continuity case needs manual review.")
    await db.commit()
    return case_view(case)

def case_view(c):
    return {"id": str(c.id), "grant_id": str(c.grant_id), "owner_id": str(c.owner_id), "requester_id": str(c.requester_id),
        "reviewer_id": str(c.reviewer_id), "event": c.event, "statement": c.statement,
        "status": c.status, "expires_at": c.expires_at, "evidence_ids": c.evidence_ids, "created_at": c.created_at}

@router.get("/cases")
async def cases(user=Depends(require_user), db=Depends(get_db)):
    rows = (await db.execute(select(LegacyCase).where((LegacyCase.owner_id == user.id) |
        (LegacyCase.requester_id == user.id) | (LegacyCase.reviewer_id == user.id))
        .order_by(LegacyCase.created_at.desc()))).scalars()
    return [case_view(c) for c in rows]

async def case_for(db, cid, uid):
    c = await db.get(LegacyCase, cid, populate_existing=True)
    if not c or uid not in (c.owner_id, c.requester_id, c.reviewer_id):
        raise HTTPException(404, "Case unavailable")
    return c

@router.get("/cases/{cid}/history")
async def case_history(cid: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    c = await case_for(db, cid, user.id)
    rows = (await db.execute(select(SecurityEvent).where(SecurityEvent.owner_id == c.owner_id,
        SecurityEvent.resource == str(cid), SecurityEvent.action.like("legacy.%"))
        .order_by(SecurityEvent.created_at))).scalars()
    return [{"action": r.action, "actor_id": str(r.actor_id), "created_at": r.created_at} for r in rows]

class Review(Proof):
    decision: Literal["approved", "rejected", "additional_evidence", "revoked"]
    identity_checked: bool = False
    evidence_checked: bool = False

@router.post("/cases/{cid}/review")
async def review(cid: uuid.UUID, body: Review, request: Request, user=Depends(require_user), db=Depends(get_db)):
    c = await case_for(db, cid, user.id)
    if user.id != c.reviewer_id and not (user.id == c.owner_id and body.decision == "revoked"):
        raise HTTPException(403, "Only the designated reviewer can decide")
    await reauthenticate(db, request, user, body.password, body.code)
    g = await live_grant(db, c.grant_id)
    if body.decision == "approved":
        if c.status not in ("pending_review", "additional_evidence") or not body.identity_checked or not body.evidence_checked or not c.evidence_ids or g.revision != c.grant_revision:
            raise HTTPException(409, "Identity and evidence review are required")
        evidence = set((await db.execute(select(DocumentVersion.id).where(
            DocumentVersion.owner_id == c.requester_id,
            DocumentVersion.id.in_([uuid.UUID(v) for v in c.evidence_ids])))).scalars())
        if len(evidence) != len(c.evidence_ids):
            raise HTTPException(409, "Evidence is no longer available")
    c.status = body.decision
    log(db, c.owner_id, user.id, "legacy."+body.decision, request_id=str(c.id))
    notify(db, c.requester_id, "Continuity case decision: "+body.decision)
    await db.commit()
    return case_view(c)

class EvidenceInput(BaseModel):
    document_ids: list[uuid.UUID] = Field(min_length=1, max_length=10)

@router.post("/cases/{cid}/evidence")
async def add_evidence(cid: uuid.UUID, body: EvidenceInput, user=Depends(require_user), db=Depends(get_db)):
    c = await case_for(db, cid, user.id)
    if c.requester_id != user.id or c.status not in ("pending_review", "additional_evidence"):
        raise HTTPException(403, "Evidence submission unavailable")
    await live_grant(db, c.grant_id)
    c.evidence_ids = list(set(c.evidence_ids + await evidence_versions(db, body.document_ids, user.id)))
    c.status = "pending_review"
    log(db, c.owner_id, user.id, "legacy.evidence_added", request_id=str(c.id))
    notify(db, c.reviewer_id, "Continuity evidence was submitted.")
    await db.commit()
    return case_view(c)

@router.get("/cases/{cid}/evidence/{vid}")
async def read_evidence(cid: uuid.UUID, vid: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    c = await case_for(db, cid, user.id)
    await live_grant(db, c.grant_id)
    if user.id not in (c.reviewer_id, c.requester_id) or str(vid) not in c.evidence_ids:
        raise HTTPException(404, "Evidence unavailable")
    v = await db.get(DocumentVersion, vid)
    if not v or v.owner_id != c.requester_id:
        raise HTTPException(404, "Evidence unavailable")
    return await read_version(db, v, c.owner_id, user.id, "legacy.evidence_viewed")

async def read_version(db, v, owner, actor, action):
    import asyncio, hashlib
    settings = get_settings()
    data = Fernet(settings.encryption_key.encode()).decrypt(
        await asyncio.to_thread((settings.storage_path / v.storage_key).read_bytes))
    if hashlib.sha256(data).hexdigest() != v.sha256:
        raise HTTPException(409, "Integrity check failed")
    log(db, owner, actor, action, request_id=str(v.id))
    await db.commit()
    return Response(data, media_type=v.mime, headers={"Cache-Control":"no-store", "Content-Disposition":"attachment"})

async def disclosure_case(db, cid, uid):
    c = await case_for(db, cid, uid)
    g = await live_grant(db, c.grant_id)
    if c.requester_id != uid or c.status != "approved" or c.expires_at <= now() or g.revision != c.grant_revision:
        raise HTTPException(403, "Disclosure unavailable")
    return c, g

@router.get("/cases/{cid}/summary")
async def summary(cid: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    c, g = await disclosure_case(db, cid, user.id)
    ids = lambda key: [uuid.UUID(x) for x in g.scope.get(key, [])]
    records = (await db.execute(select(FinancialRecord).where(FinancialRecord.user_id == c.owner_id,
        FinancialRecord.id.in_(ids("records"))))).scalars().all()
    docs = (await db.execute(select(Document).where(Document.user_id == c.owner_id,
        Document.id.in_(ids("documents"))))).scalars().all()
    obs = (await db.execute(select(Obligation).where(Obligation.owner_id == c.owner_id,
        Obligation.id.in_(ids("obligations"))))).scalars().all()
    nominees = []
    for d in docs:
        pinned = await db.get(DocumentVersion, uuid.UUID(g.scope["document_versions"][str(d.id)]))
        if not pinned or pinned.storage_key != d.storage_key:
            continue
        fields = ((d.extraction or {}).get("reviewed") or {}).get("fields", [])
        nominees.extend({"document_id": str(d.id), "value": f["value"], "page": f["page"],
                         "label": "User confirmed nominee"} for f in fields if f["key"] == "nominee" and f["value"])
    log(db, c.owner_id, user.id, "legacy.disclosed", request_id=str(c.id),
        record_ids=[str(r.id) for r in records], document_ids=[str(d.id) for d in docs],
        obligation_ids=[str(o.id) for o in obs])
    await db.commit()
    return {"records": [{"id": str(r.id), "name": r.name, "category": r.category, "amount": r.amount,
                         "currency": r.currency, "label": r.source} for r in records],
        "documents": [{"id": str(d.id), "name": d.filename} for d in docs],
        "obligations": [{"name": o.name, "due": o.due, "amount": o.amount, "currency": o.currency} for o in obs],
        "nominees": nominees, "notice": "Nominees are not necessarily legal owners. Confirm requirements with institutions and qualified advisers."}

@router.get("/cases/{cid}/documents/{did}")
async def shared_doc(cid: uuid.UUID, did: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    c, g = await disclosure_case(db, cid, user.id)
    if str(did) not in g.scope.get("documents", []):
        raise HTTPException(404, "Document unavailable")
    d = await owned_document(db, did, c.owner_id)
    vid = g.scope.get("document_versions", {}).get(str(did))
    v = await db.get(DocumentVersion, uuid.UUID(vid)) if vid else None
    if not v or v.document_id != d.id or v.owner_id != c.owner_id:
        raise HTTPException(404, "Authorized version unavailable")
    return await read_version(db, v, c.owner_id, user.id, "legacy.document_disclosed")

class TaskInput(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    assignee_id: uuid.UUID
    status: Literal["open", "in_progress", "completed"] = "open"
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)

def task_view(t):
    return {"id": str(t.id), "title": t.title, "assignee_id": str(t.assignee_id),
            "status": t.status, "completed_at": t.completed_at, "evidence_ids": t.evidence_ids}

async def task_case(db, cid, uid):
    c = await case_for(db, cid, uid)
    g = await live_grant(db, c.grant_id)
    if c.status != "approved" or c.expires_at <= now() or c.grant_revision != g.revision:
        raise HTTPException(403, "Approved case required")
    return c

@router.get("/cases/{cid}/tasks")
async def tasks(cid: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    await task_case(db, cid, user.id)
    return [task_view(t) for t in (await db.execute(select(CaseTask).where(CaseTask.case_id == cid))).scalars()]

@router.post("/cases/{cid}/tasks", status_code=201)
async def create_task(cid: uuid.UUID, body: TaskInput, user=Depends(require_user), db=Depends(get_db)):
    c = await task_case(db, cid, user.id)
    if body.assignee_id not in (c.owner_id, c.requester_id, c.reviewer_id):
        raise HTTPException(400, "Assignee must be a case participant")
    evidence = await evidence_versions(db, body.document_ids, user.id)
    t = CaseTask(case_id=cid, title=body.title, assignee_id=body.assignee_id, status=body.status,
                 evidence_ids=evidence, completed_at=now() if body.status == "completed" else None)
    db.add(t)
    await db.flush()
    log(db, c.owner_id, user.id, "legacy.task_created", request_id=str(cid), task_id=str(t.id))
    await db.commit()
    return task_view(t)

@router.put("/cases/{cid}/tasks/{tid}")
async def update_task(cid: uuid.UUID, tid: uuid.UUID, body: TaskInput, user=Depends(require_user), db=Depends(get_db)):
    c = await task_case(db, cid, user.id)
    t = (await db.execute(select(CaseTask).where(CaseTask.id == tid, CaseTask.case_id == cid)
                           .with_for_update())).scalar_one_or_none()
    if not t or user.id not in (t.assignee_id, c.owner_id, c.reviewer_id):
        raise HTTPException(403, "Task unavailable")
    if body.assignee_id not in (c.owner_id, c.requester_id, c.reviewer_id):
        raise HTTPException(400, "Invalid assignee")
    t.title, t.assignee_id, t.status = body.title, body.assignee_id, body.status
    t.completed_at = now() if body.status == "completed" else None
    if body.document_ids:
        t.evidence_ids = list(set(t.evidence_ids + await evidence_versions(db, body.document_ids, user.id)))
    log(db, c.owner_id, user.id, "legacy.task_updated", request_id=str(cid), task_id=str(t.id))
    await db.commit()
    return task_view(t)

@router.get("/cases/{cid}/tasks/{tid}/evidence/{vid}")
async def task_evidence(cid: uuid.UUID, tid: uuid.UUID, vid: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    c = await task_case(db, cid, user.id)
    t = await db.get(CaseTask, tid)
    v = await db.get(DocumentVersion, vid)
    if not t or t.case_id != cid or str(vid) not in t.evidence_ids or not v or v.owner_id not in (c.owner_id, c.requester_id, c.reviewer_id):
        raise HTTPException(404, "Evidence unavailable")
    return await read_version(db, v, c.owner_id, user.id, "legacy.task_evidence_viewed")

class GuidanceInput(BaseModel):
    external_ai_consent: bool = False

class Guidance(BaseModel):
    asset_summary: str = Field(max_length=2000)
    liability_summary: str = Field(max_length=2000)
    insurance_checklist: list[str] = Field(max_length=12)
    document_checklist: list[str] = Field(max_length=12)
    action_plan: list[str] = Field(max_length=12)

@router.post("/cases/{cid}/guidance")
async def guidance(cid: uuid.UUID, body: GuidanceInput, user=Depends(require_user), db=Depends(get_db)):
    import asyncio, json, httpx
    c, g = await disclosure_case(db, cid, user.id)
    s = await summary(cid, user, db)
    counts = {}
    for r in s["records"]:
        counts[r["category"]] = counts.get(r["category"], 0) + 1
    contacts = (await db.execute(select(InstitutionContact).where(InstitutionContact.owner_id == c.owner_id,
        InstitutionContact.record_id.in_([uuid.UUID(r["id"]) for r in s["records"]])))).scalars().all()
    result = Guidance(asset_summary="Review the selected asset records in the case summary.",
        liability_summary="Confirm outstanding balances and repayment dates directly with lenders.",
        insurance_checklist=["Contact the insurer through its official channel.", "Ask which claim forms and evidence are required."],
        document_checklist=["Check the institution's current identification and authority requirements."],
        action_plan=["Review the permitted records.", "Confirm procedures with each institution and a qualified adviser.",
                     "Track administrative tasks and retain confirmation receipts."])
    source = "template_guidance"
    if body.external_ai_consent:
        settings = get_settings()
        if not settings.openai_api_key or not settings.openai_model:
            raise HTTPException(400, "AI provider is not configured")
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.post("https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": "Bearer " + settings.openai_api_key},
                    json={"model": settings.openai_model, "response_format": {"type": "json_object"},
                          "messages": [{"role":"system", "content":"Provide cautious administrative guidance, not legal advice. Never assert legal authority or institution requirements. Return JSON matching this schema: " + json.dumps(Guidance.model_json_schema())},
                                       {"role":"user", "content":"Category counts only: " + json.dumps(counts)}]})
                response.raise_for_status()
                result = Guidance.model_validate_json(response.json()["choices"][0]["message"]["content"])
                source = "ai_generated"
        except Exception:
            raise HTTPException(502, "Guidance provider unavailable") from None
    await disclosure_case(db, cid, user.id)
    log(db, c.owner_id, user.id, "legacy.guidance_generated", request_id=str(cid))
    await db.commit()
    return {"source": source, "guidance": result.model_dump(),
        "institution_contacts": [{"name": x.name, "website": x.website, "phone": x.phone, "label":"User entered, unverified"} for x in contacts],
        "contact_note": "Confirm these user-entered contacts through official institution channels.",
        "disclaimer": "Guidance is unverified. FINORA does not replace probate, succession certificates, institutional KYC or legal advice. No funds are transferred."}

@router.get("/audit")
async def security_audit(user=Depends(require_user), db=Depends(get_db)):
    rows = (await db.execute(select(SecurityEvent).where(SecurityEvent.owner_id == user.id)
        .order_by(SecurityEvent.created_at.desc()).limit(200))).scalars()
    return [{"action": x.action, "actor_id": str(x.actor_id), "resource": x.resource, "created_at": x.created_at} for x in rows]

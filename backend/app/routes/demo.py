import asyncio
import io
import uuid
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, delete
import qrcode
from app.db import get_db
from app.models import User, LoginSession, Document, now
from app.demo_models import DemoRun
from app.continuity_models import EmergencyCode, AccessRequest
from app.legacy_models import LegacyGrant, LegacyCase, SecurityEvent
from app.services.security import current_user, issue_session, public_user, digest, decrypt, limit
from app.services.demo import seed, purge
from app.config import get_settings
from app.routes import continuity, legacy, documents

router = APIRouter(prefix="/demo", tags=["isolated demo"])

async def demo_run(request, db, lock=False):
    user = await current_user(request, db)
    if not user.is_demo or not request.cookies.get("finpass_demo_session"):
        raise HTTPException(403, "Demo workspace required")
    query = select(DemoRun).where(DemoRun.expires_at > now(),
        (DemoRun.owner_id == user.id) | (DemoRun.contact_id == user.id) | (DemoRun.second_contact_id == user.id))
    run = (await db.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if not run: raise HTTPException(401, "Demo workspace expired")
    return run, user

def enter(db, response, user):
    issue_session(db, response, user, demo=True)
    return {"user": public_user(user)}

@router.post("/start")
async def start(request: Request, response: Response, db=Depends(get_db)):
    await limit(db, request, "demo-start", maximum=100)
    if request.cookies.get("finpass_demo_session"):
        try:
            _, user = await demo_run(request, db)
            return {"user": public_user(user)}
        except HTTPException:
            pass
    run, users, paths = await seed(db)
    try:
        result = enter(db, response, users[0])
        await db.commit()
        return result
    except Exception:
        for path in paths: await asyncio.to_thread(path.unlink, missing_ok=True)
        raise

class Identity(BaseModel):
    identity: Literal["owner", "contact"]

@router.post("/identity")
async def identity(body: Identity, request: Request, response: Response, db=Depends(get_db)):
    run, _ = await demo_run(request, db, lock=True)
    user = await db.get(User, run.owner_id if body.identity == "owner" else run.contact_id)
    if not user or not user.is_demo: raise HTTPException(403, "Demo identity unavailable")
    await db.execute(delete(LoginSession).where(LoginSession.digest == digest(request.cookies["finpass_demo_session"])))
    result = enter(db, response, user)
    await db.commit()
    return result

@router.get("/state")
async def state(request: Request, db=Depends(get_db)):
    run, user = await demo_run(request, db)
    requests = (await db.execute(select(AccessRequest).where(AccessRequest.owner_id == run.owner_id,
        AccessRequest.requester_id == run.contact_id).order_by(AccessRequest.created_at.desc()))).scalars().all()
    cases = (await db.execute(select(LegacyCase).where(LegacyCase.owner_id == run.owner_id,
        LegacyCase.requester_id == run.contact_id).order_by(LegacyCase.created_at.desc()))).scalars().all()
    return {"identity": "owner" if user.id == run.owner_id else "contact",
            "expires_at": run.expires_at, "requests": [continuity.request_view(r) for r in requests],
            "cases": [legacy.case_view(c) for c in cases]}

@router.get("/audit")
async def audit(request: Request, db=Depends(get_db)):
    run, _ = await demo_run(request, db)
    rows = (await db.execute(select(SecurityEvent).where(SecurityEvent.owner_id == run.owner_id)
        .order_by(SecurityEvent.created_at.desc()).limit(30))).scalars().all()
    return [{"action":r.action, "created_at":r.created_at} for r in rows]

class Scan(BaseModel):
    code: str = Field(min_length=20, max_length=128)

@router.get("/qr")
async def qr(request: Request, db=Depends(get_db)):
    run, user = await demo_run(request, db)
    if user.id != run.owner_id: raise HTTPException(403, "Owner view required")
    row = await db.get(EmergencyCode, run.owner_id)
    if not row or not row.encrypted: raise HTTPException(404, "QR revoked")
    url = get_settings().app_public_url.rstrip("/") + "/demo#scan=" + decrypt(row.encrypted)
    buf = io.BytesIO(); qrcode.make(url).save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control":"no-store"})

@router.get("/qr-link")
async def qr_link(request: Request, db=Depends(get_db)):
    run, user = await demo_run(request, db)
    if user.id != run.owner_id: raise HTTPException(403, "Owner view required")
    row = await db.get(EmergencyCode, run.owner_id)
    if not row or not row.encrypted: raise HTTPException(404, "QR revoked")
    return {"code": decrypt(row.encrypted)}

@router.post("/scan")
async def scan(body: Scan, request: Request, response: Response, db=Depends(get_db)):
    await limit(db, request, "demo-scan", maximum=100)
    run = (await db.execute(select(DemoRun).join(EmergencyCode, EmergencyCode.owner_id == DemoRun.owner_id)
        .where(EmergencyCode.digest == digest(body.code), DemoRun.expires_at > now()))).scalar_one_or_none()
    if not run: raise HTTPException(404, "Demo QR expired or revoked")
    user = await db.get(User, run.contact_id)
    result = enter(db, response, user)
    await db.commit()
    return result

class Action(BaseModel):
    action: Literal["request", "approve", "reject", "more_evidence", "revoke", "expire", "review_document",
                    "submit_evidence", "legacy_start", "legacy_more", "legacy_evidence", "legacy_approve", "guidance", "revoke_contact", "revoke_qr"]
    id: uuid.UUID | None = None
    categories: list[str] = Field(default_factory=list, max_length=7)
    scenario: Literal["hospitalization", "accident"] = "hospitalization"

@router.post("/actions")
async def action(body: Action, request: Request, db=Depends(get_db)):
    run, user = await demo_run(request, db)
    owner_actions = {"approve","reject","more_evidence","revoke","expire","review_document","legacy_more","legacy_approve",
                     "revoke_contact","revoke_qr"}
    expected = run.owner_id if body.action in owner_actions else run.contact_id
    if user.id != expected: raise HTTPException(403, "Switch to the required demo identity")
    secret = decrypt(run.encrypted_password)
    if body.action == "request":
        qr = await db.get(EmergencyCode, run.owner_id)
        if not qr or not qr.encrypted: raise HTTPException(404, "QR revoked")
        result = await continuity.request_access(continuity.RequestBody(code=decrypt(qr.encrypted),
            categories=body.categories, minutes=10, simulated_evidence=True), request, user, db)
        from app.services.continuity import log
        log(db, run.owner_id, user.id, "demo.scenario", request_id=result["id"], scenario=body.scenario)
        await db.commit()
        return result
    if body.action in {"approve","reject","more_evidence","revoke"}:
        row = await db.get(AccessRequest, body.id) if body.id else None
        if not row or row.owner_id != run.owner_id or row.requester_id != run.contact_id:
            raise HTTPException(404, "Demo request unavailable")
        decision = {"approve":"approved","reject":"rejected","more_evidence":"additional_evidence","revoke":"revoked"}[body.action]
        return await continuity.decide(row.id, continuity.Decision(password=secret, decision=decision), request, user, db)
    if body.action == "expire":
        row = await db.get(AccessRequest, body.id) if body.id else None
        if not row or row.owner_id != run.owner_id or row.requester_id != run.contact_id or row.status != "approved":
            raise HTTPException(404, "Approved demo request unavailable")
        from datetime import timedelta
        from app.services.continuity import log
        row.expires_at = now() - timedelta(seconds=1)
        log(db, run.owner_id, user.id, "demo.session_expired", request_id=str(row.id))
        await db.commit()
        return continuity.request_view(row)
    if body.action == "submit_evidence":
        row = await db.get(AccessRequest, body.id) if body.id else None
        if not row or row.owner_id != run.owner_id or row.requester_id != run.contact_id:
            raise HTTPException(404, "Demo request unavailable")
        return await continuity.evidence(row.id, user, db)
    if body.action == "review_document":
        doc = (await db.execute(select(Document).where(Document.user_id == run.owner_id,
            Document.filename == "checking-statement.pdf"))).scalar_one()
        if doc.status != "needs_review": raise HTTPException(409, "Document already reviewed")
        from app.services.intelligence import Extraction
        fields = [{**f, "value":"18450"} if f["key"] == "closing_balance" else f for f in doc.extraction["fields"]]
        return await documents.review(doc.id, Extraction(category="bank", fields=fields), user, db)
    if body.action == "legacy_start":
        grant = (await db.execute(select(LegacyGrant).where(LegacyGrant.owner_id == run.owner_id,
            LegacyGrant.requester_id == run.contact_id))).scalar_one()
        return await legacy.initiate(legacy.CaseInput(grant_id=grant.id, event="permanent_incapacity_reported",
            relationship="Sibling", statement="Synthetic continuity request for guided review."), user, db)
    if body.action in {"legacy_more","legacy_evidence","legacy_approve","guidance"}:
        case = await db.get(LegacyCase, body.id) if body.id else None
        if not case or case.owner_id != run.owner_id or case.requester_id != run.contact_id:
            raise HTTPException(404, "Demo case unavailable")
        if body.action == "legacy_evidence":
            doc = (await db.execute(select(Document).where(Document.user_id == run.contact_id,
                Document.filename == "synthetic-identity-evidence.pdf"))).scalar_one()
            return await legacy.add_evidence(case.id, legacy.EvidenceInput(document_ids=[doc.id]), user, db)
        if body.action == "guidance":
            return await legacy.guidance(case.id, legacy.GuidanceInput(), user, db)
        return await legacy.review(case.id, legacy.Review(password=secret,
            decision="additional_evidence" if body.action == "legacy_more" else "approved",
            identity_checked=body.action == "legacy_approve", evidence_checked=body.action == "legacy_approve"),
            request, user, db)
    if body.action == "revoke_contact":
        contact = (await db.execute(select(continuity.Contact).where(continuity.Contact.owner_id == run.owner_id,
            continuity.Contact.member_id == run.contact_id))).scalar_one()
        return await continuity.policy(contact.id, continuity.Policy(password=secret, active=False), request, user, db)
    if body.action == "revoke_qr":
        return await continuity.revoke_qr(user, db)
    raise HTTPException(400, "Unknown action")

@router.post("/reset")
async def reset(request: Request, response: Response, db=Depends(get_db)):
    old, _ = await demo_run(request, db, lock=True)
    run, users, paths = await seed(db)
    try:
        removed = await purge(db, old)
        result = enter(db, response, users[0])
        await db.commit()
    except Exception:
        for path in paths: await asyncio.to_thread(path.unlink, missing_ok=True)
        raise
    for path in removed: await asyncio.to_thread(path.unlink, missing_ok=True)
    return result

@router.post("/exit")
async def exit_demo(request: Request, response: Response, db=Depends(get_db)):
    run, _ = await demo_run(request, db, lock=True)
    removed = await purge(db, run)
    await db.commit()
    for path in removed: await asyncio.to_thread(path.unlink, missing_ok=True)
    response.delete_cookie("finpass_demo_session", path="/api/v1", secure=True, httponly=True, samesite="strict")
    return {"message":"Demo closed"}

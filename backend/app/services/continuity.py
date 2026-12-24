import secrets
from datetime import timedelta
from fastapi import HTTPException, Request
from sqlalchemy import select
from app.models import now, User
from app.continuity_models import Contact, EmergencyCode, AccessAudit, Notice
from app.services.security import digest, decrypt, audit, limit
from app.routes.auth import check_password, totp_step

CATEGORIES = {"emergency_documents", "insurance", "loans", "assets", "investments", "obligations", "documents"}

def log(db, owner, actor, action, **details):
    from app.legacy_models import SecurityEvent
    db.add(AccessAudit(owner_id=owner, actor_id=actor, action=action, details=details))
    db.add(SecurityEvent(owner_id=owner, actor_id=actor, action=action,
                        resource=str(details.get("request_id") or details.get("contact_id") or "")[:100]))

def notify(db, owner, message):
    db.add(Notice(user_id=owner, message=message))

async def reauthenticate(db, request: Request, user, password, code=None):
    await limit(db, request, "continuity-reauth", str(user.id), 12)
    # Serialize TOTP consumption with login and other sensitive actions.
    user = (await db.execute(select(User).where(User.id == user.id).with_for_update()
        .execution_options(populate_existing=True))).scalar_one()
    if not await check_password(password, user.password_hash):
        raise HTTPException(403, "Verification failed")
    if user.mfa_secret:
        step = totp_step(decrypt(user.mfa_secret), code or "", user.last_totp_step)
        if step is None:
            raise HTTPException(403, "A fresh authenticator code is required")
        user.last_totp_step = step

def eligible(contact, requester, categories, minutes, time=None):
    time = time or now()
    p = contact.policy or {}
    expires = p.get("expires_at")
    return bool(contact.active and contact.member_id == requester.id and requester.verified
        and categories and set(categories) <= set(p.get("categories", []))
        and minutes <= p.get("minutes", 60) and minutes > 0
        and (not expires or time.isoformat() < expires))

def code_valid(code):
    return secrets.token_urlsafe(32), code

def qr_active(row, time=None):
    return bool(row and row.digest and row.expires_at and row.expires_at > (time or now()))

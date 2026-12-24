import asyncio
import hashlib
import hmac
import logging
import os
import secrets
import smtplib
import ssl
import httpx
from email.message import EmailMessage
from pathlib import Path
from datetime import timedelta
from cryptography.fernet import Fernet
from pwdlib import PasswordHash
from fastapi import HTTPException, Request
from sqlalchemy import select, case
from sqlalchemy.dialects.postgresql import insert
from app.config import get_settings
from app.models import User, LoginSession, AuthToken, RateBucket, AuditLog, now

passwords = PasswordHash.recommended()
dummy_hash = passwords.hash(secrets.token_urlsafe(32))

def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()

def encrypt(value: str) -> str:
    return Fernet(get_settings().encryption_key.encode()).encrypt(value.encode()).decode()

def decrypt(value: str) -> str:
    return Fernet(get_settings().encryption_key.encode()).decrypt(value.encode()).decode()

def audit(db, user_id, event, resource=""):
    from app.legacy_models import SecurityEvent
    db.add(AuditLog(user_id=user_id, event=event))
    db.add(SecurityEvent(owner_id=user_id, actor_id=user_id, action=event, resource=str(resource)[:100]))

async def limit(db, request: Request, scope: str, identity: str = "", maximum: int = 10, ip_maximum: int | None = None):
    # Shared PostgreSQL counters work across API workers. Trust proxy headers only at a configured proxy.
    ip = request.client.host if request.client else "unknown"
    keys = [(digest(f"{scope}:ip:{ip}"), ip_maximum or maximum)]
    if identity:
        keys.append((digest(f"{scope}:identity:{identity.lower()}"), maximum))
    for key, threshold in keys:
        expires = now() + timedelta(minutes=15)
        stmt = insert(RateBucket).values(key=key, count=1, expires_at=expires)
        stmt = stmt.on_conflict_do_update(index_elements=[RateBucket.key], set_={
            "count": case((RateBucket.expires_at <= now(), 1), else_=RateBucket.count + 1),
            "expires_at": case((RateBucket.expires_at <= now(), expires), else_=RateBucket.expires_at),
        }).returning(RateBucket.count)
        count = (await db.execute(stmt)).scalar_one()
        await db.commit()
        if count > threshold:
            raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")

async def current_user(request: Request, db):
    demo_token = request.cookies.get("finpass_demo_session", "")
    if demo_token:
        from app.demo_models import DemoRun
        user = (await db.execute(select(User).join(LoginSession, LoginSession.user_id == User.id).where(
            LoginSession.digest == digest(demo_token), LoginSession.expires_at > now(),
            User.is_demo.is_(True), User.verified.is_(True)))).scalar_one_or_none()
        if user:
            run = (await db.execute(select(DemoRun).where(DemoRun.expires_at > now(),
                (DemoRun.owner_id == user.id) | (DemoRun.contact_id == user.id) |
                (DemoRun.second_contact_id == user.id)))).scalar_one_or_none()
            if run:
                return user
        raise HTTPException(401, "Demo session expired")
    token = request.cookies.get("finpass_session", "")
    if not token or len(token) > 128:
        raise HTTPException(401, "Authentication required")
    user = (await db.execute(select(User).join(LoginSession, LoginSession.user_id == User.id).where(
        LoginSession.digest == digest(token), LoginSession.expires_at > now(), User.verified.is_(True)
    ))).scalar_one_or_none()
    if not user or user.is_demo:
        raise HTTPException(401, "Session expired")
    return user

def issue_session(db, response, user, demo=False, remember=False):
    token = secrets.token_urlsafe(48)
    seconds = 7200 if demo else 2592000 if remember else 43200
    db.add(LoginSession(user_id=user.id, digest=digest(token), expires_at=now() + timedelta(seconds=seconds)))
    cookie_age = seconds if demo or remember else None
    response.set_cookie("finpass_demo_session" if demo else "finpass_session", token, max_age=cookie_age, httponly=True,
                        secure=get_settings().cookie_secure, samesite="strict", path="/api/v1")

def issue_token(db, user_id, purpose, minutes):
    token = secrets.token_urlsafe(48)
    db.add(AuthToken(user_id=user_id, digest=digest(token), purpose=purpose,
                     expires_at=now() + timedelta(minutes=minutes)))
    return token

async def consume_token(db, token, purpose):
    conditions = (AuthToken.digest == digest(token), AuthToken.purpose == purpose,
                  AuthToken.expires_at > now(), AuthToken.consumed.is_(False))
    uid = (await db.execute(select(AuthToken.user_id).where(*conditions))).scalar_one_or_none()
    if not uid:
        raise HTTPException(400, "Invalid or expired token")
    # Use the same user-then-token lock order as session and MFA changes.
    await db.execute(select(User.id).where(User.id == uid).with_for_update())
    row = (await db.execute(select(AuthToken).where(*conditions).with_for_update())).scalar_one_or_none()
    if not row:
        raise HTTPException(400, "Invalid or expired token")
    row.consumed = True
    return row.user_id

def send_mail_sync(email, subject, body):
    config = get_settings()
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = config.smtp_from, email, subject
    msg.set_content(body)
    if config.dev_mailbox_dir:
        # Explicit development-only capture. Messages contain one-time links.
        directory = Path(config.dev_mailbox_dir).resolve()
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = directory / (secrets.token_hex(16) + ".eml")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as output:
            output.write(msg.as_bytes())
        return
    if config.brevo_api_key:
        from email.utils import parseaddr
        name, address = parseaddr(config.smtp_from)
        try:
            response = httpx.post("https://api.brevo.com/v3/smtp/email",
                headers={"api-key": config.brevo_api_key},
                json={"sender": {"name": name or "FINORA", "email": address},
                      "to": [{"email": email}], "subject": subject, "textContent": body},
                timeout=10)
            response.raise_for_status()
        except httpx.HTTPError:
            raise OSError("Transactional email provider rejected the request") from None
        return
    with smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=10) as smtp:
        if config.smtp_starttls:
            smtp.starttls(context=ssl.create_default_context())
        if config.smtp_username:
            smtp.login(config.smtp_username, config.smtp_password)
        smtp.send_message(msg)

async def send_link(email, purpose, token):
    url = f"{get_settings().app_public_url.rstrip('/')}/{purpose}#token={token}"
    try:
        await asyncio.to_thread(send_mail_sync, email, f"FINORA {purpose}", f"Open this link to continue: {url}")
    except (OSError, smtplib.SMTPException) as exc:
        # Do not log addresses, message bodies, tokens or SMTP error text.
        logging.getLogger(__name__).warning("Authentication mail delivery failed (%s)", type(exc).__name__)
        return False
    return True

def email_otp_code(token):
    # A secret-keyed derivation keeps codes out of the database and API responses.
    key = get_settings().encryption_key.encode()
    value = hmac.new(key, ("finora-email-otp:" + token).encode(), hashlib.sha256).digest()
    return f"{int.from_bytes(value, 'big') % 1_000_000:06d}"

async def send_email_otp(email, token):
    try:
        await asyncio.to_thread(send_mail_sync, email, "FINORA verification code",
            f"Your FINORA verification code is {email_otp_code(token)}. It expires in 10 minutes.")
    except (OSError, smtplib.SMTPException) as exc:
        logging.getLogger(__name__).warning("Authentication mail delivery failed (%s)", type(exc).__name__)
        return False
    return True

def public_user(user):
    return {"id": str(user.id), "full_name": user.full_name, "email": user.email,
            "phone": user.phone, "mfa_enabled": bool(user.mfa_secret), "is_demo": user.is_demo,
            "google_linked": bool(user.google_subject), "password_set": user.password_set}

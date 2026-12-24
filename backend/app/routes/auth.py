import asyncio
import time
import re
import secrets
import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator
from sqlalchemy import select, delete
from sqlalchemy.exc import IntegrityError
from app.db import get_db
from app.deps import require_user
from app.models import User, LoginSession, AuthToken
from app.services.security import (passwords, dummy_hash, digest, limit, audit, issue_session,
    issue_token, consume_token, send_link, public_user, encrypt, decrypt, send_email_otp, email_otp_code)
from app.models import now
from app.config import get_settings

router = APIRouter(prefix="/auth", tags=["authentication"])

@router.get("/email/status")
async def email_status():
    settings = get_settings()
    return {"local_capture": settings.environment == "development" and bool(settings.dev_mailbox_dir)}

class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    remember: bool = False

class Profile(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    phone: str = Field(pattern=r"^\+[1-9][0-9]{7,14}$")

    @field_validator("phone", mode="before")
    @classmethod
    def normalize_phone(cls, value):
        if not isinstance(value, str):
            return value
        value = re.sub(r"[\s()\-]", "", value.strip())
        # Accept a local Indian mobile number as well as international E.164.
        if re.fullmatch(r"[6-9][0-9]{9}", value):
            value = "+91" + value
        return value

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, value):
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Name is too short")
        return value

class Register(Profile):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    confirm_password: str = Field(max_length=128)

    @model_validator(mode="after")
    def match(self):
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self

class EmailRequest(BaseModel):
    email: EmailStr

class TokenRequest(BaseModel):
    token: str = Field(min_length=20, max_length=128)

class Reset(TokenRequest):
    password: str = Field(min_length=12, max_length=128)
    confirm_password: str = Field(max_length=128)

    @model_validator(mode="after")
    def match(self):
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self

class Code(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$")

class Challenge(Code):
    token: str = Field(min_length=20, max_length=128)
    remember: bool = False

class EmailChallenge(TokenRequest, Code):
    remember: bool = False

class EmailResend(TokenRequest):
    pass

async def deliver_otp(email, token):
    if not await send_email_otp(email, token):
        raise HTTPException(503, "Email delivery is unavailable. Please try again later.")

async def finish_email_otp(body, request, response, db):
    await limit(db, request, "email-otp", digest(body.token), 5, ip_maximum=60)
    row = (await db.execute(select(AuthToken).where(AuthToken.digest == digest(body.token),
        AuthToken.purpose.in_(["email-register", "email-login"]), AuthToken.expires_at > now(),
        AuthToken.consumed.is_(False)))).scalar_one_or_none()
    if not row or not secrets_equal(email_otp_code(body.token), body.code):
        raise HTTPException(400, "Invalid or expired email code")
    purpose = row.purpose
    uid = await consume_token(db, body.token, purpose)
    user = await locked_user(db, uid)
    if user.is_demo or (purpose == "email-login" and not user.verified):
        raise HTTPException(400, "Invalid or expired email code")
    if purpose == "email-register":
        user.verified = True
        audit(db, uid, "account.verified")
    if user.mfa_secret:
        token = issue_token(db, uid, "mfa", 5)
        await db.commit()
        return {"mfa_token": token}
    issue_session(db, response, user, remember=body.remember)
    response.delete_cookie("finpass_demo_session", path="/api/v1", secure=True, httponly=True, samesite="strict")
    audit(db, uid, "session.email_otp_login")
    await db.commit()
    return {"user": public_user(user)}

@router.post("/email-otp/verify")
async def verify_email_otp(body: EmailChallenge, request: Request, response: Response, db=Depends(get_db)):
    return await finish_email_otp(body, request, response, db)

@router.post("/email-otp/resend")
async def resend_email_otp(body: EmailResend, request: Request, db=Depends(get_db)):
    await limit(db, request, "email-otp-resend", digest(body.token), 3, ip_maximum=30)
    row = (await db.execute(select(AuthToken).where(AuthToken.digest == digest(body.token),
        AuthToken.purpose.in_(["email-register", "email-login"]), AuthToken.expires_at > now(),
        AuthToken.consumed.is_(False)))).scalar_one_or_none()
    if not row:
        raise HTTPException(400, "Code request expired. Start again.")
    await limit(db, request, "email-otp-resend-user", str(row.user_id), 5, ip_maximum=30)
    user = await locked_user(db, row.user_id)
    # Recheck after locking to prevent concurrent resends from issuing multiple codes.
    await db.refresh(row, with_for_update=True)
    if row.consumed or row.expires_at <= now() or user.is_demo:
        raise HTTPException(400, "Code request expired. Start again.")
    row.consumed = True
    token = issue_token(db, user.id, row.purpose, 10)
    await db.commit()
    await deliver_otp(user.email, token)
    return {"email_otp_token": token}

class Reauth(BaseModel):
    password: str = Field(min_length=1, max_length=128)

async def check_password(password, hashed):
    return await asyncio.to_thread(passwords.verify, password, hashed)

async def locked_user(db, uid):
    return (await db.execute(select(User).where(User.id == uid).with_for_update()
        .execution_options(populate_existing=True))).scalar_one()

async def revoke_other_sessions(db, uid, request):
    current = digest(request.cookies.get("finpass_session", ""))
    await db.execute(delete(LoginSession).where(LoginSession.user_id == uid, LoginSession.digest != current))
    await db.execute(delete(AuthToken).where(AuthToken.user_id == uid, AuthToken.purpose == "mfa"))

def totp_step(secret, code, last_step=None):
    current = int(time.time()) // 30
    totp = pyotp.TOTP(secret)
    for step in (current, current - 1, current + 1):
        if (last_step is None or step > last_step) and secrets_equal(totp.at(step * 30), code):
            return step
    return None

def secrets_equal(a, b):
    import secrets
    return secrets.compare_digest(a, b)

@router.post("/register", status_code=202)
async def register(body: Register, request: Request, db=Depends(get_db)):
    email = str(body.email).lower()
    if email.endswith("@demo.invalid"):
        raise HTTPException(400, "Reserved email domain")
    await limit(db, request, "register", email, maximum=5, ip_maximum=15)
    existing = (await db.execute(select(User).where(User.email == email).with_for_update())).scalar_one_or_none()
    token = secrets.token_urlsafe(48)
    if not existing or (not existing.verified and not existing.is_demo):
        hashed = await asyncio.to_thread(passwords.hash, body.password)
        if existing:
            user = existing
            user.full_name, user.phone, user.password_hash = body.full_name, body.phone, hashed
            await db.execute(delete(AuthToken).where(AuthToken.user_id == user.id,
                AuthToken.purpose.in_(["verify", "email-register"])))
        else:
            user = User(full_name=body.full_name, phone=body.phone, email=email, password_hash=hashed)
            db.add(user)
        try:
            await db.flush()
            token = issue_token(db, user.id, "email-register", 10)
            audit(db, user.id, "account.registration_started")
            await db.commit()
        except IntegrityError:
            await db.rollback()
        else:
            await deliver_otp(email, token)
    return {"email_otp_token": token, "message": "Enter the code sent to your email to finish registration."}

@router.post("/verify")
async def verify(body: TokenRequest, request: Request, db=Depends(get_db)):
    await limit(db, request, "verify", maximum=30)
    uid = await consume_token(db, body.token, "verify")
    user = await db.get(User, uid)
    user.verified = True
    audit(db, uid, "account.verified")
    await db.commit()
    return {"message": "Account verified. You can sign in."}

@router.post("/resend-verification", status_code=202)
async def resend(body: EmailRequest, request: Request, db=Depends(get_db)):
    email = str(body.email).lower()
    await limit(db, request, "resend", email, 5)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    token = secrets.token_urlsafe(48)
    if user and not user.is_demo and not user.verified:
        token = issue_token(db, user.id, "email-register", 10)
        await db.commit()
        await deliver_otp(email, token)
    return {"email_otp_token": token, "message": "If eligible, a verification code has been sent."}

@router.post("/login")
async def login(body: Credentials, request: Request, response: Response, db=Depends(get_db)):
    email = str(body.email).lower()
    await limit(db, request, "login", email, 10)
    user = (await db.execute(select(User).where(User.email == email).with_for_update())).scalar_one_or_none()
    valid = await check_password(body.password, user.password_hash if user else dummy_hash)
    if not valid or not user or user.is_demo:
        if user:
            audit(db, user.id, "session.login_failed")
            await db.commit()
        raise HTTPException(401, "Invalid credentials or unverified account")
    token = issue_token(db, user.id, "email-login" if user.verified else "email-register", 10)
    await db.commit()
    await deliver_otp(user.email, token)
    return {"email_otp_token": token}

@router.post("/mfa/verify")
async def mfa_verify(body: Challenge, request: Request, response: Response, db=Depends(get_db)):
    await limit(db, request, "mfa", digest(body.token), 8)
    uid = await consume_token(db, body.token, "mfa")
    user = (await db.execute(select(User).where(User.id == uid).with_for_update())).scalar_one()
    step = totp_step(decrypt(user.mfa_secret), body.code, user.last_totp_step) if user.mfa_secret else None
    if step is None:
        raise HTTPException(401, "Invalid authentication code")
    user.last_totp_step = step
    issue_session(db, response, user, remember=body.remember)
    response.delete_cookie("finpass_demo_session", path="/api/v1", secure=True, httponly=True, samesite="strict")
    audit(db, uid, "session.mfa_login")
    await db.commit()
    return {"user": public_user(user)}

@router.post("/logout")
async def logout(request: Request, response: Response, db=Depends(get_db)):
    if request.cookies.get("finpass_demo_session"):
        await db.execute(delete(LoginSession).where(LoginSession.digest == digest(request.cookies["finpass_demo_session"])))
        await db.commit()
        response.delete_cookie("finpass_demo_session", path="/api/v1", secure=True, httponly=True, samesite="strict")
        return {"message": "Demo signed out"}
    session = (await db.execute(select(LoginSession).where(
        LoginSession.digest == digest(request.cookies.get("finpass_session", ""))))).scalar_one_or_none()
    if session:
        audit(db, session.user_id, "session.logout")
    await db.execute(delete(LoginSession).where(LoginSession.digest == digest(request.cookies.get("finpass_session", ""))))
    await db.commit()
    response.delete_cookie("finpass_session", path="/api/v1", secure=True, httponly=True, samesite="strict")
    return {"message": "Signed out"}

@router.post("/forgot-password", status_code=202)
async def forgot(body: EmailRequest, request: Request, db=Depends(get_db)):
    email = str(body.email).lower()
    await limit(db, request, "forgot", email, 5)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user and user.verified and not user.is_demo:
        token = issue_token(db, user.id, "reset", 20)
        await db.commit()
        await send_link(email, "reset", token)
    return {"message": "If eligible, a password reset link has been sent."}

@router.post("/reset-password")
async def reset(body: Reset, request: Request, db=Depends(get_db)):
    await limit(db, request, "reset", maximum=30)
    uid = await consume_token(db, body.token, "reset")
    user = (await db.execute(select(User).where(User.id == uid).with_for_update())).scalar_one()
    user.password_hash = await asyncio.to_thread(passwords.hash, body.password)
    user.password_set = True
    await db.execute(delete(LoginSession).where(LoginSession.user_id == uid))
    await db.execute(delete(AuthToken).where(AuthToken.user_id == uid))
    audit(db, uid, "password.reset")
    await db.commit()
    return {"message": "Password updated. Sign in again."}

@router.get("/me")
async def me(user=Depends(require_user)):
    return public_user(user)

@router.patch("/me")
async def update_profile(body: Profile, user=Depends(require_user), db=Depends(get_db)):
    user.full_name, user.phone = body.full_name, body.phone
    audit(db, user.id, "profile.updated")
    await db.commit()
    return public_user(user)

@router.post("/mfa/setup")
async def mfa_setup(body: Reauth, request: Request, user=Depends(require_user), db=Depends(get_db)):
    await limit(db, request, "mfa-setup", str(user.id), 8)
    user = await locked_user(db, user.id)
    if user.mfa_secret or not await check_password(body.password, user.password_hash):
        raise HTTPException(400, "Unable to set up MFA")
    secret = pyotp.random_base32()
    user.pending_mfa = encrypt(secret)
    await db.commit()
    return {"secret": secret, "uri": pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="FINORA")}

@router.post("/mfa/enable")
async def mfa_enable(body: Code, request: Request, user=Depends(require_user), db=Depends(get_db)):
    await limit(db, request, "mfa-enable", str(user.id), 8)
    user = await locked_user(db, user.id)
    step = totp_step(decrypt(user.pending_mfa), body.code) if user.pending_mfa else None
    if step is None:
        raise HTTPException(400, "Invalid authentication code")
    user.mfa_secret, user.pending_mfa, user.last_totp_step = user.pending_mfa, None, step
    await revoke_other_sessions(db, user.id, request)
    audit(db, user.id, "mfa.enabled")
    await db.commit()
    return public_user(user)

class Disable(Code, Reauth):
    pass

@router.post("/mfa/disable")
async def mfa_disable(body: Disable, request: Request, user=Depends(require_user), db=Depends(get_db)):
    await limit(db, request, "mfa-disable", str(user.id), 8)
    user = await locked_user(db, user.id)
    if not user.mfa_secret or not await check_password(body.password, user.password_hash) or totp_step(
        decrypt(user.mfa_secret), body.code, user.last_totp_step) is None:
        raise HTTPException(400, "Invalid credentials or code")
    user.mfa_secret, user.pending_mfa, user.last_totp_step = None, None, None
    await revoke_other_sessions(db, user.id, request)
    audit(db, user.id, "mfa.disabled")
    await db.commit()
    return public_user(user)

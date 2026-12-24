"""Optional Google OpenID Connect sign-in and explicit account linking."""
import asyncio
import base64
import hashlib
import json
import secrets
import uuid
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from google.auth.transport.requests import Request as GoogleRequest
from google.auth.exceptions import GoogleAuthError
from requests.exceptions import RequestException
from google.oauth2 import id_token
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.db import get_db
from app.deps import require_user
from app.models import User, LoginSession, now
from app.routes.auth import Reauth, Code, Challenge, EmailChallenge, EmailResend, check_password, mfa_verify, finish_email_otp, deliver_otp, resend_email_otp
from app.services.security import audit, digest, issue_session, issue_token, limit, passwords

router = APIRouter(prefix="/auth/google", tags=["google authentication"])
COOKIE = "finpass_google_flow"
COOKIE_PATH = "/api/v1/auth/google"

def configured():
    s = get_settings()
    return bool(s.google_client_id.strip() and s.google_client_secret.strip())

def cipher():
    return Fernet(get_settings().encryption_key.encode())

def seal(data):
    return cipher().encrypt(json.dumps(data).encode()).decode()

def unseal(value):
    try:
        return json.loads(cipher().decrypt(value.encode(), ttl=600))
    except (InvalidToken, ValueError, TypeError, UnicodeError):
        raise HTTPException(400, "Invalid or expired sign-in attempt")

def cookie(response, name, value):
    response.set_cookie(name, value, max_age=600, httponly=True,
        secure=get_settings().cookie_secure, samesite="lax", path=COOKIE_PATH)

def clear(response, name):
    response.delete_cookie(name, path=COOKIE_PATH, secure=get_settings().cookie_secure,
        httponly=True, samesite="lax")

def frontend(result):
    return RedirectResponse(get_settings().app_public_url.rstrip("/") + "/login?" +
        urlencode({"google": result}), status_code=303)

def flow(link=None, remember=False):
    if not configured():
        raise HTTPException(503, "Google sign-in is not configured")
    s = get_settings()
    verifier = secrets.token_urlsafe(48)
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": s.google_client_id, "redirect_uri": s.google_redirect_uri,
        "response_type": "code", "scope": "openid email profile", "state": state,
        "nonce": nonce, "code_challenge": challenge, "code_challenge_method": "S256",
        "prompt": "select_account",
    })
    return url, seal({"state": state, "nonce": nonce, "verifier": verifier,
                      "link": link, "remember": remember})

@router.get("/status")
async def status():
    return {"configured": configured()}

@router.get("/start")
async def start(request: Request, remember: bool = False, db=Depends(get_db)):
    await limit(db, request, "google-start", maximum=60)
    url, state = flow(remember=remember)
    response = RedirectResponse(url, status_code=303)
    cookie(response, COOKIE, state)
    return response

@router.post("/link")
async def link(body: Reauth, request: Request, response: Response, user=Depends(require_user), db=Depends(get_db)):
    await limit(db, request, "google-link", str(user.id), 8)
    if user.is_demo or user.google_subject or not await check_password(body.password, user.password_hash):
        raise HTTPException(400, "Unable to link Google account")
    token = request.cookies.get("finpass_session", "")
    url, state = flow(link={"user_id": str(user.id), "session_digest": digest(token)})
    cookie(response, COOKIE, state)
    return {"authorization_url": url}

def verify_identity(token, audience):
    return id_token.verify_oauth2_token(token, GoogleRequest(), audience)

@router.get("/callback")
async def callback(request: Request, code: str = "", state: str = "", db=Depends(get_db)):
    response = frontend("error")
    clear(response, COOKIE)
    if not configured() or not code or len(code) > 4096 or not state:
        return response
    try:
        context = unseal(request.cookies.get(COOKIE, ""))
        if not secrets.compare_digest(context["state"], state):
            return response
        s = get_settings()
        async with httpx.AsyncClient(timeout=15) as client:
            exchange = await client.post("https://oauth2.googleapis.com/token", data={
                "code": code, "client_id": s.google_client_id, "client_secret": s.google_client_secret,
                "redirect_uri": s.google_redirect_uri, "grant_type": "authorization_code",
                "code_verifier": context["verifier"],
            })
            exchange.raise_for_status()
            token = exchange.json()["id_token"]
        claims = await asyncio.to_thread(verify_identity, token, s.google_client_id)
        if not secrets.compare_digest(str(claims.get("nonce", "")), context["nonce"]):
            return response
        if claims.get("email_verified") is not True or not claims.get("sub") or not claims.get("email"):
            return response
        email = str(claims["email"]).lower()
        subject = str(claims["sub"])
        if len(email) > 254 or len(subject) > 255 or email.endswith("@demo.invalid"):
            return response
    except (HTTPException, GoogleAuthError, RequestException, httpx.HTTPError, ValueError, KeyError, TypeError):
        return response

    user = (await db.execute(select(User).where(User.google_subject == subject))).scalar_one_or_none()
    link_context = context.get("link")
    if link_context:
        target = (await db.execute(select(User).where(User.id == uuid.UUID(link_context["user_id"]))
            .with_for_update())).scalar_one_or_none()
        session = (await db.execute(select(LoginSession).where(
            LoginSession.digest == link_context["session_digest"],
            LoginSession.user_id == target.id if target else LoginSession.user_id.is_(None),
            LoginSession.expires_at > now()))).scalar_one_or_none()
        if not target or not session or target.is_demo or not target.verified or target.email != email or (
                user and user.id != target.id) or (target.google_subject and target.google_subject != subject):
            return response
        target.google_subject = subject
        audit(db, target.id, "google.linked")
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            return response
        result = RedirectResponse(get_settings().app_public_url.rstrip("/") + "/settings?google=linked", status_code=303)
        clear(result, COOKIE)
        return result

    if not user:
        existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if existing:
            result = frontend("link_required")
            clear(result, COOKIE)
            return result
        hashed = await asyncio.to_thread(passwords.hash, secrets.token_urlsafe(48))
        name = str(claims.get("name") or email.split("@")[0]).strip()[:100] or "FINORA user"
        user = User(email=email, full_name=name, phone="", password_hash=hashed, password_set=False,
                    verified=True, google_subject=subject)
        db.add(user)
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            return response
        audit(db, user.id, "account.google_registered")
    # Serialize session issuance with MFA changes and password resets.
    user = (await db.execute(select(User).where(User.id == user.id).with_for_update()
        .execution_options(populate_existing=True))).scalar_one()
    if user.is_demo or not user.verified:
        return response
    challenge = issue_token(db, user.id, "email-login", 10)
    await db.commit()
    try:
        await deliver_otp(user.email, challenge)
    except HTTPException:
        result = frontend("error")
        clear(result, COOKIE)
        return result
    result = frontend("otp")
    cookie(result, "finpass_google_otp", seal({"token": challenge, "remember": context["remember"]}))
    clear(result, COOKIE)
    return result

@router.post("/otp")
async def google_otp(body: Code, request: Request, response: Response, db=Depends(get_db)):
    context = unseal(request.cookies.get("finpass_google_otp", ""))
    result = await finish_email_otp(EmailChallenge(token=context["token"], code=body.code,
        remember=context["remember"]), request, response, db)
    clear(response, "finpass_google_otp")
    if result.get("mfa_token"):
        cookie(response, "finpass_google_mfa", seal({"token": result["mfa_token"], "remember": context["remember"]}))
        return {"mfa_token": "google"}
    return result

@router.post("/otp/resend")
async def google_otp_resend(request: Request, response: Response, db=Depends(get_db)):
    context = unseal(request.cookies.get("finpass_google_otp", ""))
    result = await resend_email_otp(EmailResend(token=context["token"]), request, db)
    cookie(response, "finpass_google_otp", seal({"token": result["email_otp_token"], "remember": context["remember"]}))
    return {"sent": True}

@router.post("/mfa")
async def google_mfa(body: Code, request: Request, response: Response, db=Depends(get_db)):
    context = unseal(request.cookies.get("finpass_google_mfa", ""))
    challenge = Challenge(code=body.code, token=context["token"], remember=context["remember"])
    result = await mfa_verify(challenge, request, response, db)
    clear(response, "finpass_google_mfa")
    return result

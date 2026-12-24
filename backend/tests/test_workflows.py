"""Integration tests against an explicitly named, disposable PostgreSQL test database."""
import os
import secrets
import time
from urllib.parse import urlparse
import pytest

url = os.environ.get("TEST_DATABASE_URL", "")
if not url:
    pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database", allow_module_level=True)
if not urlparse(url).path.endswith("_test"):
    raise RuntimeError("TEST_DATABASE_URL must name a database ending in _test")
from cryptography.fernet import Fernet
os.environ["DATABASE_URL"] = url
os.environ["ENCRYPTION_KEY"] = Fernet.generate_key().decode()
os.environ["COOKIE_SECURE"] = "false"
os.environ["ENVIRONMENT"] = "development"
os.environ["FRONTEND_ORIGINS"] = "http://localhost:5173"

import pymupdf as fitz
import httpx
import pyotp
from sqlalchemy import delete
from app.db import Base, engine, Session
from app.main import app
from app.models import User
from app.routes import auth
from app.services import intelligence
from app.continuity_models import EmergencyCode, AccessRequest, Obligation, Notice
from app.services.security import passwords, decrypt
from app.services.obligations import deliver
from app.routes import continuity
from app.models import now
from datetime import timedelta
from app.services.security import email_otp_code

@pytest.fixture(autouse=True)
def capture_email_codes(monkeypatch):
    async def delivered(email, token):
        return True
    monkeypatch.setattr(auth, "send_email_otp", delivered)

async def verify_challenge(client, token, remember=False):
    return await client.post("/api/v1/auth/email-otp/verify",
        json={"token": token, "code": email_otp_code(token), "remember": remember})

async def password_login(client, path, *, json):
    response = await client.post(path, json=json)
    if response.status_code == 200 and "email_otp_token" in response.json():
        return await verify_challenge(client, response.json()["email_otp_token"], json.get("remember", False))
    return response

@pytest.mark.asyncio
async def test_email_otp_registration_login_and_expiry(monkeypatch):
    from app.services import security
    from app.models import AuthToken
    from sqlalchemy import update
    messages = []
    monkeypatch.setattr(auth, "send_email_otp", security.send_email_otp)
    monkeypatch.setattr(security, "send_mail_sync", lambda email, subject, body: messages.append((email, body)))
    email = "otp-" + secrets.token_hex(8) + "@example.com"
    password = "Synthetic-otp-password-2026"
    transport = httpx.ASGITransport(app=app, client=("otp-" + secrets.token_hex(8), 12345))
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test",
                                     headers={"Origin": "http://localhost:5173"}) as client:
            result = await client.post("/api/v1/auth/register", json={"full_name": "Synthetic OTP",
                "email": email, "phone": "90000 00000", "password": password, "confirm_password": password})
            assert result.status_code == 202
            token = result.json()["email_otp_token"]
            code = messages[-1][1].split("code is ")[1].split(".")[0]
            assert messages[-1][0] == email and len(code) == 6
            assert set(result.json()) == {"email_otp_token", "message"}
            assert (await client.get("/api/v1/auth/me")).status_code == 401
            wrong = "000000" if code != "000000" else "111111"
            assert (await client.post("/api/v1/auth/email-otp/verify", json={"token": token, "code": wrong})).status_code == 400
            assert (await client.post("/api/v1/auth/email-otp/verify", json={"token": token, "code": code})).status_code == 200
            assert (await client.get("/api/v1/auth/me")).json()["email"] == email
            assert (await client.post("/api/v1/auth/email-otp/verify", json={"token": token, "code": code})).status_code == 400
            await client.post("/api/v1/auth/logout", json={})
            login = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
            token = login.json()["email_otp_token"]
            assert (await client.get("/api/v1/auth/me")).status_code == 401
            resent = await client.post("/api/v1/auth/email-otp/resend", json={"token": token})
            assert resent.status_code == 200
            new_token = resent.json()["email_otp_token"]
            assert (await client.post("/api/v1/auth/email-otp/verify",
                json={"token": token, "code": email_otp_code(token)})).status_code == 400
            async with Session() as db:
                await db.execute(update(AuthToken).where(AuthToken.digest == security.digest(new_token))
                                 .values(expires_at=now()-timedelta(seconds=1)))
                await db.commit()
            assert (await client.post("/api/v1/auth/email-otp/verify",
                json={"token": new_token, "code": email_otp_code(new_token)})).status_code == 400
    finally:
        async with Session() as db:
            await db.execute(delete(User).where(User.email == email))
            await db.commit()
        await engine.dispose()

@pytest.mark.asyncio
async def test_auth_records_and_private_documents(monkeypatch, tmp_path):
    from app.config import get_settings
    get_settings().storage_dir = str(tmp_path)
    links = {}
    async def capture(email, purpose, token):
        links[(email, purpose)] = token
        return True
    monkeypatch.setattr(auth, "send_link", capture)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    suffix = secrets.token_hex(6)
    emails = [f"test-{suffix}-{i}@example.com" for i in range(2)]
    password = "Synthetic-test-password-2026"
    transport = httpx.ASGITransport(app=app, client=("test-" + secrets.token_hex(8), 12345))
    headers = {"Origin": "http://localhost:5173"}
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=headers) as a, \
                   httpx.AsyncClient(transport=transport, base_url="http://test", headers=headers) as b:
            assert (await a.get("/api/v1/records")).status_code == 401
            assert (await a.post("/api/v1/auth/login", headers={"Origin": "https://untrusted.example"}, json={})).status_code == 403
            for client, email in zip((a, b), emails):
                registration = {"full_name": "Synthetic User", "email": email, "phone": "+12025550123",
                                "password": password, "confirm_password": password}
                registration_result = await client.post("/api/v1/auth/register", json=registration)
                assert registration_result.status_code == 202
                assert (await client.get("/api/v1/auth/me")).status_code == 401
                assert (await verify_challenge(client, registration_result.json()["email_otp_token"])).status_code == 200
                login = await password_login(client, "/api/v1/auth/login", json={"email": email, "password": password})
                assert login.status_code == 200 and "HttpOnly" in login.headers["set-cookie"]
            from app.models import LoginSession
            from sqlalchemy import update
            import uuid
            user_id = uuid.UUID((await a.get("/api/v1/auth/me")).json()["id"])
            async with Session() as db:
                await db.execute(update(LoginSession).where(LoginSession.user_id == user_id)
                    .values(expires_at=now()-timedelta(seconds=1)))
                await db.commit()
            assert (await a.get("/api/v1/auth/me")).status_code == 401
            assert (await password_login(a, "/api/v1/auth/login", json={"email":emails[0],"password":password})).status_code == 200
            record = {"category": "bank_account", "name": "Synthetic checking", "amount": "1000.00", "currency": "USD"}
            created = await a.post("/api/v1/records", json=record)
            assert created.status_code == 201
            rid = created.json()["id"]
            assert (await a.post("/api/v1/records", json=record)).status_code == 409
            assert (await b.put(f"/api/v1/records/{rid}", json=record)).status_code == 404
            summary = "/api/v1/records/summary/dashboard"
            assert float((await a.get(summary)).json()["currencies"]["USD"]["assets"]) == 1000
            record["amount"] = "1250.00"
            assert (await a.put(f"/api/v1/records/{rid}", json=record)).status_code == 200
            assert float((await a.get(summary)).json()["currencies"]["USD"]["net"]) == 1250
            assert (await a.delete(f"/api/v1/records/{rid}")).status_code == 200
            assert not (await a.get(summary)).json()["currencies"]
            pdf = fitz.open()
            pdf.new_page().insert_text((72, 72), "Synthetic bank statement\nClosing balance 1000 USD")
            data = pdf.tobytes()
            pdf.close()
            upload = await a.post("/api/v1/documents", files={"file": ("synthetic.pdf", data, "application/pdf")},
                                  data={"consent": "false", "category": "bank"})
            assert upload.status_code == 201
            did = upload.json()["id"]
            assert (await b.get(f"/api/v1/documents/{did}/download")).status_code == 404
            assert (await a.get(f"/api/v1/documents/{did}/download")).content == data
            from app.legacy_models import DocumentVersion
            from app.config import get_settings
            from sqlalchemy import select
            from cryptography.fernet import Fernet
            import uuid
            async with Session() as db:
                version = (await db.execute(select(DocumentVersion).where(
                    DocumentVersion.document_id == uuid.UUID(did)))).scalar_one()
                stored = get_settings().storage_path / version.storage_key
                original = stored.read_bytes()
                stored.write_bytes(Fernet(get_settings().encryption_key.encode()).encrypt(b"tampered"))
                assert (await a.get(f"/api/v1/documents/{did}/download")).status_code == 409
                stored.write_bytes(original)
            assert (await a.get(f"/api/v1/documents/{did}")).json()["status"] == "awaiting_extraction"
            get_settings().openai_api_key = "test-only"
            get_settings().openai_model = "test-only"
            stored.write_bytes(Fernet(get_settings().encryption_key.encode()).encrypt(b"tampered"))
            assert (await a.post(f"/api/v1/documents/{did}/extract", data={"consent": "true"})).status_code == 202
            assert (await a.get(f"/api/v1/documents/{did}")).json()["status"] == "processing_failed"
            stored.write_bytes(original)
            assert (await a.delete(f"/api/v1/documents/{did}")).status_code == 200
            # Stub only the external provider. The upload, validation, review and persistence are real.
            get_settings().openai_api_key = "test-only"
            get_settings().openai_model = "test-only"
            monkeypatch.setattr(intelligence, "call_llm", lambda pages: intelligence.validate_extraction({
                "category": "bank", "fields": [
                    {"key": "bank_name", "value": "Synthetic Bank", "page": 1, "confidence": 0.95},
                    {"key": "closing_balance", "value": "1000", "page": 1, "confidence": 0.9},
                    {"key": "currency", "value": "USD", "page": 1, "confidence": 0.9},
                ]}, len(pages)).model_dump())
            upload = await a.post("/api/v1/documents", files={"file": ("synthetic.pdf", data, "application/pdf")},
                                  data={"consent": "true", "category": "bank"})
            did = upload.json()["id"]
            doc = (await a.get(f"/api/v1/documents/{did}")).json()
            assert doc["status"] == "needs_review"
            assert (await a.patch(f"/api/v1/documents/{did}/review", json=doc["extraction"])).status_code == 200
            linked = await a.post(f"/api/v1/records/from-document/{did}", json=record)
            assert linked.status_code == 201 and linked.json()["source"] == "document_supported"
            assert float((await a.get(summary)).json()["currencies"]["USD"]["assets"]) == 1250
            exact = await a.post(f"/api/v1/records/from-document/{did}", json={
                "category":"bank_account","name":"Synthetic Bank","amount":"1000","currency":"USD"})
            assert exact.status_code == 201 and exact.json()["source"] == "ai_extracted"
            assert exact.json()["document_version_id"]
            assert (await a.delete("/api/v1/records/" + exact.json()["id"])).status_code == 200
            assert (await a.delete("/api/v1/records/" + linked.json()["id"])).status_code == 200
            assert (await a.delete(f"/api/v1/documents/{did}")).status_code == 200
            assert (await a.post("/api/v1/documents", files={"file": ("bad.pdf", b"not a pdf", "application/pdf")})).status_code == 400
            from PIL import Image, ImageDraw
            import io
            image = Image.new("RGB", (600, 150), "white")
            ImageDraw.Draw(image).text((20, 20), "Synthetic statement 1000 USD", fill="black")
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            image_upload = await a.post("/api/v1/documents", files={"file": ("synthetic.png", buffer.getvalue(), "image/png")})
            assert image_upload.status_code == 201
            image_id = image_upload.json()["id"]
            assert (await a.get("/api/v1/documents/" + image_id)).json()["status"] in ("awaiting_extraction", "processing_failed")
            assert (await b.get("/api/v1/documents/" + image_id + "/download")).status_code == 404
            assert (await a.delete("/api/v1/documents/" + image_id)).status_code == 200
            async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=headers) as other_session:
                assert (await password_login(other_session, "/api/v1/auth/login", json={"email":emails[0], "password":password})).status_code == 200
                setup = await a.post("/api/v1/auth/mfa/setup", json={"password": password})
                assert setup.status_code == 200
                totp = pyotp.TOTP(setup.json()["secret"])
                assert (await a.post("/api/v1/auth/mfa/enable", json={"code": totp.now()})).status_code == 200
                assert (await other_session.get("/api/v1/auth/me")).status_code == 401
            assert (await a.post("/api/v1/auth/logout", json={})).status_code == 200
            assert (await a.get("/api/v1/auth/me")).status_code == 401
            assert (await a.get("/api/v1/records")).status_code == 401
            challenge = await password_login(a, "/api/v1/auth/login", json={"email": emails[0], "password": password})
            assert "mfa_token" in challenge.json()
            code = totp.at(time.time() + 30)
            assert (await a.post("/api/v1/auth/mfa/verify", json={"token": challenge.json()["mfa_token"], "code": code})).status_code == 200
            assert (await a.post("/api/v1/auth/logout", json={})).status_code == 200
            assert (await a.post("/api/v1/auth/forgot-password", json={"email": emails[0]})).status_code == 202
            reset = {"token": links[(emails[0], "reset")], "password": "New-synthetic-password-2026",
                     "confirm_password": "New-synthetic-password-2026"}
            assert (await a.post("/api/v1/auth/reset-password", json=reset)).status_code == 200
            assert (await a.post("/api/v1/auth/reset-password", json=reset)).status_code == 400
            assert (await a.get("/api/v1/auth/me")).status_code == 401
    finally:
        async with Session() as db:
            await db.execute(delete(User).where(User.email.in_(emails)))
            await db.commit()
        await engine.dispose()

@pytest.mark.asyncio
async def test_continuity_isolation_and_reminders(monkeypatch):
    suffix = secrets.token_hex(6)
    emails = [f"continuity-{suffix}-{i}@example.com" for i in range(2)]
    password = "Synthetic-continuity-password"
    links = {}
    async def invite(email, token):
        links[email] = token
        return True
    monkeypatch.setattr(continuity, "send_invite", invite)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        for email in emails:
            db.add(User(full_name="Synthetic User", email=email, phone="+12025550123",
                        password_hash=passwords.hash(password), verified=True))
        await db.commit()
    transport = httpx.ASGITransport(app=app, client=("test-" + secrets.token_hex(8), 12345))
    headers = {"Origin": "http://localhost:5173"}
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=headers) as a, \
                   httpx.AsyncClient(transport=transport, base_url="http://test", headers=headers) as b:
            for client, email in zip((a,b), emails):
                assert (await password_login(client, "/api/v1/auth/login", json={"email": email, "password": password})).status_code == 200
            owner = (await a.get("/api/v1/auth/me")).json()["id"]
            contact = await a.post("/api/v1/continuity/contacts", json={"name":"Test Contact", "email":emails[1],
                "phone":"+12025550123", "relationship":"Sibling", "password":password})
            assert contact.status_code == 201
            cid = contact.json()["id"]
            assert (await b.post("/api/v1/continuity/accept", json={"token":links[emails[1]]})).status_code == 200
            due = now().date().isoformat()
            body = {"name":"Synthetic EMI", "category":"emi", "due":due, "amount":"100", "currency":"USD", "lead_days":1}
            ob = await a.post("/api/v1/obligations", json=body)
            assert ob.status_code == 201
            oid = ob.json()["id"]
            dashboard = (await a.get("/api/v1/records/summary/dashboard")).json()
            assert dashboard["monitor_upcoming"][0]["id"] == oid
            assert not (await b.get("/api/v1/records/summary/dashboard")).json()["monitor_upcoming"]
            assert (await b.put("/api/v1/obligations/"+oid, json=body)).status_code == 404
            assert (await a.put("/api/v1/obligations/"+oid, json={**body, "lead_days":2})).status_code == 200
            notices = (await a.get("/api/v1/continuity/notifications")).json()
            assert any("Synthetic EMI" in n["message"] for n in notices)
            again = (await a.get("/api/v1/continuity/notifications")).json()
            assert sum("Synthetic EMI" in n["message"] for n in again) == sum("Synthetic EMI" in n["message"] for n in notices)
            expired = await a.post("/api/v1/obligations", json={**body, "name":"Expired reminder",
                "due":(now().date()-timedelta(days=2)).isoformat()})
            assert expired.status_code == 201
            assert not any("Expired reminder" in n["message"] for n in (await a.get("/api/v1/continuity/notifications")).json())
            assert not any("Synthetic EMI" in n["message"] for n in (await b.get("/api/v1/continuity/notifications")).json())
            assert (await a.put("/api/v1/continuity/contacts/"+cid+"/policy", json={"password":password,
                "categories":["obligations"], "obligation_ids":[oid], "minutes":30})).status_code == 200
            assert (await a.post("/api/v1/continuity/qr", json={"password":password})).status_code == 200
            async with Session() as db:
                import uuid
                qr = await db.get(EmergencyCode, uuid.UUID(owner))
                code = decrypt(qr.encrypted)
            assert (await b.post("/api/v1/continuity/requests", json={"code":code, "categories":["assets"], "minutes":10})).status_code == 404
            req = await b.post("/api/v1/continuity/requests", json={"code":code, "categories":["obligations"], "minutes":10, "simulated_evidence":True})
            rid = req.json()["id"]
            assert (await b.get("/api/v1/continuity/requests/"+rid+"/disclosure")).status_code == 403
            assert (await b.post("/api/v1/continuity/requests/"+rid+"/decision", json={"password":password,"decision":"approved"})).status_code == 404
            assert (await a.post("/api/v1/continuity/requests/"+rid+"/decision", json={"password":password,"decision":"approved"})).status_code == 200
            data = await b.get("/api/v1/continuity/requests/"+rid+"/disclosure")
            assert data.status_code == 200 and data.json()["obligations"][0]["name"] == "Synthetic EMI"
            async with Session() as db:
                r = await db.get(AccessRequest, uuid.UUID(rid))
                r.expires_at = now()-timedelta(seconds=1)
                await db.commit()
            assert (await b.get("/api/v1/continuity/requests/"+rid+"/disclosure")).status_code == 403
            async with Session() as db:
                r = await db.get(AccessRequest, uuid.UUID(rid))
                r.expires_at = now()+timedelta(minutes=10)
                await db.commit()
            assert (await a.put("/api/v1/continuity/contacts/"+cid+"/policy", json={"password":password,
                "categories":[], "minutes":30})).status_code == 200
            assert (await b.get("/api/v1/continuity/requests/"+rid+"/disclosure")).status_code == 403
            assert (await a.delete("/api/v1/continuity/qr")).status_code == 200
            assert (await b.post("/api/v1/continuity/requests", json={"code":code,"categories":["obligations"],"minutes":10})).status_code == 404
    finally:
        async with Session() as db:
            await db.execute(delete(User).where(User.email.in_(emails)))
            await db.commit()
        await engine.dispose()

@pytest.mark.asyncio
async def test_legacy_vault_and_authorization(monkeypatch, tmp_path):
    from app.config import get_settings
    from app.legacy_models import SecurityEvent
    get_settings().storage_dir = str(tmp_path)
    emails = [f"legacy-{secrets.token_hex(6)}@example.com" for _ in range(2)]
    password = "Synthetic-legacy-password"
    links = {}
    async def invite(email, token):
        links[email] = token
        return True
    monkeypatch.setattr(continuity, "send_invite", invite)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with Session() as db:
        for email in emails:
            db.add(User(full_name="Synthetic User", email=email, phone="+12025550123",
                        password_hash=passwords.hash(password), verified=True))
        await db.commit()
    transport = httpx.ASGITransport(app=app, client=("test-" + secrets.token_hex(8), 12345))
    headers = {"Origin": "http://localhost:5173"}
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=headers) as a, \
                   httpx.AsyncClient(transport=transport, base_url="http://test", headers=headers) as b:
            for client, email in zip((a,b), emails):
                assert (await password_login(client, "/api/v1/auth/login", json={"email":email,"password":password})).status_code == 200
            cid = (await a.post("/api/v1/continuity/contacts", json={"name":"Contact","email":emails[1],
                "phone":"+12025550123","relationship":"Sibling","password":password})).json()["id"]
            assert (await b.post("/api/v1/continuity/accept", json={"token":links[emails[1]]})).status_code == 200
            pdf = fitz.open()
            pdf.new_page().insert_text((72,72), "Synthetic statement")
            data = pdf.tobytes()
            pdf.close()
            upload = lambda: {"file": ("synthetic.pdf", data, "application/pdf")}
            doc = (await a.post("/api/v1/documents", files=upload())).json()["id"]
            assert (await b.get("/api/v1/documents/"+doc+"/versions")).status_code == 404
            assert (await a.post("/api/v1/documents/"+doc+"/versions", files=upload())).status_code == 201
            versions = (await a.get("/api/v1/documents/"+doc+"/versions")).json()
            assert len(versions) == 2 and versions[0]["sha256"] == versions[1]["sha256"]
            assert (await b.get("/api/v1/documents/"+doc+"/versions/1/download")).status_code == 404
            record = (await a.post("/api/v1/records", json={"category":"bank_account","name":"Synthetic bank",
                "amount":"1000","currency":"USD"})).json()["id"]
            evidence = (await b.post("/api/v1/documents", files=upload())).json()["id"]
            grant = await a.post("/api/v1/legacy/grants", json={"password":password, "requester_contact":cid,
                "record_ids":[record], "document_ids":[doc], "expires_at":(now()+timedelta(days=1)).isoformat()})
            assert grant.status_code == 201
            gid = grant.json()["id"]
            case = await b.post("/api/v1/legacy/cases", json={"grant_id":gid,"event":"death_reported",
                "relationship":"Sibling","statement":"Synthetic report for testing","evidence_ids":[evidence]})
            assert case.status_code == 201
            case = case.json()
            path = "/api/v1/legacy/cases/"+case["id"]
            assert (await b.get(path+"/summary")).status_code == 403
            assert (await b.post(path+"/review", json={"password":password,"decision":"approved",
                "identity_checked":True,"evidence_checked":True})).status_code == 403
            assert (await a.get(path+"/evidence/"+case["evidence_ids"][0])).status_code == 200
            assert (await a.post(path+"/review", json={"password":password,"decision":"approved",
                "identity_checked":True,"evidence_checked":True})).status_code == 200
            assert (await b.get(path+"/summary")).json()["records"][0]["id"] == record
            assert (await b.get(path+"/documents/"+doc)).status_code == 200
            assert (await b.post(path+"/guidance", json={})).json()["source"] == "template_guidance"
            institution = await a.post("/api/v1/legacy/institutions", json={"record_id":record,
                "name":"Synthetic institution", "website":"https://example.com", "phone":"+12025550123"})
            assert institution.status_code == 201
            assert (await b.get("/api/v1/legacy/institutions")).json() == []
            assert (await b.post(path+"/guidance", json={})).json()["institution_contacts"][0]["label"] == "User entered, unverified"
            requester = (await b.get("/api/v1/auth/me")).json()["id"]
            task = await b.post(path+"/tasks", json={"title":"Contact institution", "assignee_id":requester})
            assert task.status_code == 201
            assert (await b.put(path+"/tasks/"+task.json()["id"], json={"title":"Contact institution",
                "assignee_id":requester,"status":"in_progress"})).status_code == 200
            # A later revision must not expand the previously authorized document.
            replacement = fitz.open()
            replacement.new_page().insert_text((72,72), "Private replacement")
            revised = replacement.tobytes()
            replacement.close()
            assert (await a.post("/api/v1/documents/"+doc+"/versions",
                files={"file":("replacement.pdf",revised,"application/pdf")})).status_code == 201
            assert (await b.get(path+"/documents/"+doc)).content == data
            assert not any(x["resource"] == doc for x in (await b.get("/api/v1/legacy/audit")).json())
            from sqlalchemy import text
            from sqlalchemy.exc import DBAPIError
            async with Session() as db:
                with pytest.raises(DBAPIError):
                    await db.execute(text("UPDATE security_events SET action='tampered'"))
                await db.rollback()
            assert (await a.delete("/api/v1/legacy/grants/"+gid)).status_code == 200
            assert (await b.get(path+"/summary")).status_code == 403
            assert (await a.post("/api/v1/documents", files={"file":("bad.pdf",b"<script>bad</script>","application/pdf")})).status_code == 400
    finally:
        async with Session() as db:
            await db.execute(delete(User).where(User.email.in_(emails)))
            await db.commit()
        await engine.dispose()

@pytest.mark.asyncio
async def test_development_seed(monkeypatch, tmp_path):
    from app.config import get_settings
    from app.models import Document, FinancialRecord
    from sqlalchemy import select
    from scripts import seed_continuity_demo
    get_settings().storage_dir = str(tmp_path)
    monkeypatch.setattr(seed_continuity_demo.getpass, "getpass", lambda prompt: "Synthetic-seed-password")
    emails = ["owner@finpass.example", "contact@finpass.example"]
    async with Session() as db:
        if (await db.execute(select(User).where(User.email.in_(emails)))).scalars().first():
            pytest.skip("Demo seed accounts already exist in the test database")
    try:
        await seed_continuity_demo.main()
        async with Session() as db:
            owner = (await db.execute(select(User).where(User.email == emails[0]))).scalar_one()
            assert len((await db.execute(select(FinancialRecord).where(FinancialRecord.user_id == owner.id))).scalars().all()) == 2
            doc = (await db.execute(select(Document).where(Document.user_id == owner.id))).scalar_one()
            assert (tmp_path / doc.storage_key).exists()
    finally:
        async with Session() as db:
            await db.execute(delete(User).where(User.email.in_(emails)))
            await db.commit()
        await engine.dispose()

@pytest.mark.asyncio
async def test_continuity_product_scenarios(monkeypatch, tmp_path):
    """Real API/database workflow with synthetic documents and a stubbed external model."""
    import uuid
    from sqlalchemy import select, update
    from app.config import get_settings
    from app.models import FinancialRecord, AuthToken
    from app.services.provenance import digest_scope
    get_settings().storage_dir = str(tmp_path)
    monkeypatch.setattr(get_settings(), "openai_api_key", "test-only")
    monkeypatch.setattr(get_settings(), "openai_model", "test-only")
    suffix = secrets.token_hex(6)
    emails = [f"owner-{suffix}@example.com", f"contact-{suffix}@example.com"]
    password = "Synthetic-journey-password-2026"
    links = {}
    async def mail(email, purpose, token):
        links[(email, purpose)] = token
        return True
    async def invite(email, token):
        links[(email, "invite")] = token
        return True
    monkeypatch.setattr(auth, "send_link", mail)
    monkeypatch.setattr(continuity, "send_invite", invite)
    monkeypatch.setattr(intelligence, "call_llm", lambda pages: intelligence.validate_extraction({
        "category":"bank", "fields":[
            {"key":"bank_name","value":"Example Community Bank","page":1,"confidence":0.9},
            {"key":"closing_balance","value":"12500.50","page":1,"confidence":0.8},
            {"key":"currency","value":"USD","page":1,"confidence":0.9}]}, len(pages)).model_dump())
    transport = httpx.ASGITransport(app=app, client=("journey-" + suffix, 12345))
    headers = {"Origin":"http://localhost:5173"}
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=headers) as a, \
                   httpx.AsyncClient(transport=transport, base_url="http://test", headers=headers) as b:
            async def chunks():
                for _ in range(180):
                    yield b"x" * 65536
            oversized = await a.post("/api/v1/documents", content=chunks(),
                headers={"Content-Type":"multipart/form-data; boundary=x"})
            assert oversized.status_code == 413
            for client, email in zip((a,b), emails):
                registration = {"full_name":"Synthetic Owner" if client is a else "Synthetic Contact",
                    "email":email,"phone":"+12025550123","password":password,"confirm_password":password}
                registered = await client.post("/api/v1/auth/register", json=registration)
                assert registered.status_code == 202
                assert (await verify_challenge(client, registered.json()["email_otp_token"])).status_code == 200
                assert (await password_login(client, "/api/v1/auth/login", json={"email":email,"password":password})).status_code == 200
            pdf = fitz.open()
            pdf.new_page().insert_text((72,72), "SYNTHETIC STATEMENT\nExample Community Bank\nClosing balance 12,500.50 USD")
            data = pdf.tobytes()
            pdf.close()
            upload = await a.post("/api/v1/documents", files={"file":("statement.pdf",data,"application/pdf")},
                                  data={"consent":"true"})
            assert upload.status_code == 201
            did = upload.json()["id"]
            doc = (await a.get("/api/v1/documents/"+did)).json()
            assert doc["status"] == "needs_review"
            fields = {f["key"]:f for f in doc["extraction"]["fields"]}
            assert fields["closing_balance"]["text_match"] is True
            assert fields["opening_balance"]["value"] is None
            fields["closing_balance"]["value"] = "12501"
            reviewed = await a.patch("/api/v1/documents/"+did+"/review", json=doc["extraction"])
            assert reviewed.status_code == 200
            corrected = {f["key"]:f for f in reviewed.json()["extraction"]["reviewed"]["fields"]}
            assert corrected["closing_balance"]["confidence"] is None
            body = {"category":"bank_account","name":"Example Community Bank","amount":"12501","currency":"USD"}
            record = await a.post("/api/v1/records/from-document/"+did, json=body)
            assert record.status_code == 201 and record.json()["source"] == "document_supported"
            rid = record.json()["id"]
            assert (await b.get("/api/v1/documents/"+did+"/download")).status_code == 404
            for category, name, amount in [("home_loan","Synthetic mortgage","80000"),
                ("health_insurance","Synthetic health cover",None), ("mutual_fund","Synthetic fund","3000"),
                ("other_asset","Unvalued asset",None)]:
                assert (await a.post("/api/v1/records", json={"category":category,"name":name,
                    "amount":amount,"currency":"USD"})).status_code == 201
            totals = (await a.get("/api/v1/records/summary/dashboard")).json()["currencies"]["USD"]
            assert totals["assets"] is None and totals["net"] is None
            obligation = await a.post("/api/v1/obligations", json={"name":"Synthetic mortgage EMI",
                "category":"emi","due":(now().date()+timedelta(days=4)).isoformat(),
                "amount":"850","currency":"USD","recurrence":"monthly","lead_days":7,"document_id":did})
            assert obligation.status_code == 201
            assert (await a.get("/api/v1/continuity/notifications")).status_code == 200
            contact = await a.post("/api/v1/continuity/contacts", json={"name":"Synthetic Contact",
                "email":emails[1],"phone":"+12025550123","relationship":"Sibling","password":password})
            cid = contact.json()["id"]
            assert (await b.post("/api/v1/continuity/accept", json={"token":links[(emails[1],"invite")]})).status_code == 200
            policy = {"password":password,"categories":["assets","obligations"],
                "obligation_ids":[obligation.json()["id"]],"minutes":30}
            assert (await a.put("/api/v1/continuity/contacts/"+cid+"/policy", json=policy)).status_code == 200
            assert (await a.post("/api/v1/continuity/qr", json={"password":password})).status_code == 200
            qr = await a.get("/api/v1/continuity/qr/image")
            assert qr.status_code == 200 and qr.headers["content-type"] == "image/png"
            link = (await a.get("/api/v1/continuity/qr/link")).json()["url"]
            import importlib.util, io
            if importlib.util.find_spec("zxingcpp"):
                import zxingcpp
                from PIL import Image
                scanned = zxingcpp.read_barcode(Image.open(io.BytesIO(qr.content)))
                assert scanned and scanned.text == link
            code = link.split("#code=")[1]
            assert (await b.post("/api/v1/continuity/requests", json={"code":code,
                "categories":["documents"],"minutes":10})).status_code == 404
            async def request():
                r = await b.post("/api/v1/continuity/requests", json={"code":code,
                    "categories":["obligations"],"minutes":10,"simulated_evidence":True})
                assert r.status_code == 201
                return r.json()["id"]
            request_id = await request()
            path = "/api/v1/continuity/requests/"+request_id
            assert (await b.get(path+"/disclosure")).status_code == 403
            assert (await a.post(path+"/decision", json={"password":password,"decision":"approved"})).status_code == 200
            disclosed = (await b.get(path+"/disclosure")).json()
            assert list(disclosed) == ["obligations"] and disclosed["obligations"][0]["name"] == "Synthetic mortgage EMI"
            owner_id = uuid.UUID((await a.get("/api/v1/auth/me")).json()["id"])
            async with Session() as db:
                await db.execute(update(EmergencyCode).where(EmergencyCode.owner_id == owner_id)
                    .values(expires_at=now()-timedelta(seconds=1)))
                await db.commit()
            assert (await b.get(path+"/disclosure")).status_code == 403
            async with Session() as db:
                await db.execute(update(EmergencyCode).where(EmergencyCode.owner_id == owner_id)
                    .values(expires_at=now()+timedelta(days=90)))
                await db.commit()
            # An accident or hospitalization request still needs an owner decision.
            other = await request()
            assert (await b.get("/api/v1/continuity/requests/"+other+"/disclosure")).status_code == 403
            # Changing a selected obligation invalidates an existing approval.
            ob = obligation.json()
            update_body = {k:ob[k] for k in ("name","category","due","amount","currency","recurrence","lead_days","document_id","active")}
            update_body["amount"] = "900"
            assert (await a.put("/api/v1/obligations/"+ob["id"], json=update_body)).status_code == 200
            assert (await b.get(path+"/disclosure")).status_code == 403
            async with Session() as db:
                await db.execute(update(AccessRequest).where(AccessRequest.id == uuid.UUID(request_id))
                    .values(expires_at=now()-timedelta(seconds=1)))
                await db.commit()
            assert (await b.get(path+"/disclosure")).status_code == 403
            grant = await a.post("/api/v1/legacy/grants", json={"password":password,"requester_contact":cid,
                "record_ids":[rid],"document_ids":[did],"expires_at":(now()+timedelta(days=1)).isoformat()})
            assert grant.status_code == 201
            case = await b.post("/api/v1/legacy/cases", json={"grant_id":grant.json()["id"],
                "event":"permanent_incapacity_reported","relationship":"Sibling",
                "statement":"Synthetic long-term request for manual review","evidence_ids":[]})
            assert case.status_code == 201
            cp = "/api/v1/legacy/cases/"+case.json()["id"]
            decision = {"password":password,"decision":"approved","identity_checked":True,"evidence_checked":True}
            assert (await a.post(cp+"/review", json=decision)).status_code == 409
            assert (await a.post(cp+"/review", json={**decision,"decision":"additional_evidence"})).status_code == 200
            evidence = await b.post("/api/v1/documents", files={"file":("synthetic-evidence.pdf",data,"application/pdf")})
            assert (await b.post(cp+"/evidence", json={"document_ids":[evidence.json()["id"]]})).status_code == 200
            assert (await a.post(cp+"/review", json=decision)).status_code == 200
            assert (await b.get(cp+"/summary")).status_code == 200
            assert (await b.post(cp+"/guidance", json={})).json()["source"] == "template_guidance"
            assert (await a.put("/api/v1/records/"+rid, json={**body,"amount":"13000"})).status_code == 200
            assert (await b.get(cp+"/summary")).status_code == 403
            # Expired QR links cannot be used for new requests or existing grants.
            assert (await a.get("/api/v1/continuity/qr/status")).json()["active"] is True
            async with Session() as db:
                await db.execute(update(EmergencyCode).where(EmergencyCode.owner_id ==
                    uuid.UUID((await a.get("/api/v1/auth/me")).json()["id"]))
                    .values(expires_at=now()-timedelta(seconds=1)))
                await db.commit()
            assert (await a.get("/api/v1/continuity/qr/status")).json()["active"] is False
            assert (await a.get("/api/v1/continuity/qr/image")).status_code == 404
            assert (await b.post("/api/v1/continuity/requests", json={"code":code,
                "categories":["obligations"],"minutes":10,"simulated_evidence":True})).status_code == 404
            assert (await a.put("/api/v1/continuity/contacts/"+cid+"/policy", json={**policy,"active":False})).status_code == 200
            assert (await b.get(cp+"/summary")).status_code == 403
            import json
            from app.continuity_models import AccessAudit
            from app.legacy_models import SecurityEvent
            owner_id = uuid.UUID((await a.get("/api/v1/auth/me")).json()["id"])
            async with Session() as db:
                events = (await db.execute(select(SecurityEvent).where(SecurityEvent.owner_id == owner_id))).scalars().all()
                history = (await db.execute(select(AccessAudit).where(AccessAudit.owner_id == owner_id))).scalars().all()
                logged = json.dumps([(e.action,e.resource) for e in events] +
                                    [(e.action,e.details) for e in history], default=str)
                assert password not in logged
                assert all(token not in logged for token in links.values())
                assert code not in logged and "SYNTHETIC STATEMENT" not in logged
    finally:
        async with Session() as db:
            await db.execute(delete(User).where(User.email.in_(emails)))
            await db.commit()
        await engine.dispose()

@pytest.mark.asyncio
async def test_isolated_interactive_demo(tmp_path):
    from app.config import get_settings
    get_settings().storage_dir = str(tmp_path)
    transport = httpx.ASGITransport(app=app, client=("demo-test-"+secrets.token_hex(4), 12345))
    headers = {"Origin":"http://localhost:5173"}
    async with httpx.AsyncClient(transport=transport,base_url="http://test",headers=headers) as demo, \
               httpx.AsyncClient(transport=transport,base_url="http://test",headers=headers) as other:
        async def post(path, body={}):
            return await demo.post("/api/v1/demo/"+path, json=body)
        start = await post("start")
        assert start.status_code == 200, start.text
        owner_id = start.json()["user"]["id"]
        second = await other.post("/api/v1/demo/start", json={})
        assert second.status_code == 200 and second.json()["user"]["id"] != owner_id
        assert (await demo.get("/api/v1/records")).status_code == 200
        assert (await demo.post("/api/v1/records",json={})).status_code == 403
        qr = await demo.get("/api/v1/demo/qr")
        assert qr.status_code == 200 and qr.headers["content-type"] == "image/png"
        code = (await demo.get("/api/v1/demo/qr-link")).json()["code"]
        assert (await post("actions", {"action":"review_document"})).status_code == 200
        assert (await post("scan", {"code":code})).status_code == 200
        assert (await demo.get("/api/v1/records")).json() == []
        denied = await post("actions", {"action":"request","categories":["investments"]})
        assert denied.status_code == 404
        req = await post("actions", {"action":"request","categories":["insurance","obligations"],"scenario":"accident"})
        assert req.status_code == 200, req.text
        rid = req.json()["id"]
        assert (await demo.get("/api/v1/continuity/requests/"+rid+"/disclosure")).status_code == 403
        assert (await post("identity", {"identity":"owner"})).status_code == 200
        assert (await post("actions", {"action":"approve","id":rid})).status_code == 200
        await post("identity", {"identity":"contact"})
        disclosed = await demo.get("/api/v1/continuity/requests/"+rid+"/disclosure")
        assert disclosed.status_code == 200 and set(disclosed.json()) == {"insurance","obligations"}
        await post("identity", {"identity":"owner"})
        await post("actions", {"action":"expire","id":rid})
        await post("identity", {"identity":"contact"})
        assert (await demo.get("/api/v1/continuity/requests/"+rid+"/disclosure")).status_code == 403
        case = await post("actions", {"action":"legacy_start"})
        assert case.status_code == 200, case.text
        cid = case.json()["id"]
        await post("identity", {"identity":"owner"})
        assert (await post("actions", {"action":"legacy_more","id":cid})).status_code == 200
        await post("identity", {"identity":"contact"})
        assert (await post("actions", {"action":"legacy_evidence","id":cid})).status_code == 200
        await post("identity", {"identity":"owner"})
        assert (await post("actions", {"action":"legacy_approve","id":cid})).status_code == 200
        await post("identity", {"identity":"contact"})
        assert (await demo.get("/api/v1/legacy/cases/"+cid+"/summary")).status_code == 200
        assert (await post("actions", {"action":"guidance","id":cid})).status_code == 200
        reset = await post("reset")
        assert reset.status_code == 200 and reset.json()["user"]["id"] != owner_id
        assert (await other.get("/api/v1/demo/state")).status_code == 200
        assert (await demo.get("/api/v1/demo/state")).json()["requests"] == []
        assert (await post("exit")).status_code == 200
        await other.post("/api/v1/demo/exit", json={})
    await engine.dispose()

def test_google_id_token_signature_audience_and_issuer(monkeypatch):
    import base64
    import json
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from cryptography.x509.oid import NameOID
    from app.routes import google_auth
    from google.auth.exceptions import GoogleAuthError

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Synthetic Google certificate")])
    stamp = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(stamp - timedelta(days=1))
        .not_valid_after(stamp + timedelta(days=1)).sign(key, hashes.SHA256()))
    pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    def request(*args, **kwargs):
        return SimpleNamespace(status=200, data=json.dumps({"test-key": pem}).encode())
    monkeypatch.setattr(google_auth, "GoogleRequest", lambda: request)
    def b64(value):
        return base64.urlsafe_b64encode(value).rstrip(b"=")
    def signed(**changes):
        claims = {"iss": "https://accounts.google.com", "aud": "test-client", "sub": "synthetic-subject",
                  "iat": int(stamp.timestamp()), "exp": int(stamp.timestamp()) + 600, **changes}
        body = b64(json.dumps({"alg": "RS256", "kid": "test-key"}).encode()) + b"." + b64(json.dumps(claims).encode())
        return (body + b"." + b64(key.sign(body, padding.PKCS1v15(), hashes.SHA256()))).decode()
    assert google_auth.verify_identity(signed(), "test-client")["sub"] == "synthetic-subject"
    for token in (signed(aud="other-client"), signed(iss="https://untrusted.example"),
                  signed(exp=int(stamp.timestamp()) - 1000)):
        with pytest.raises((GoogleAuthError, ValueError)):
            google_auth.verify_identity(token, "test-client")

@pytest.mark.asyncio
async def test_google_signin_state_link_and_mfa(monkeypatch):
    from types import SimpleNamespace
    from urllib.parse import parse_qs, urlparse
    from app.config import get_settings
    from app.routes import google_auth
    from app.services.security import encrypt, passwords
    from sqlalchemy import select
    from app.models import LoginSession
    import uuid

    settings = get_settings()
    monkeypatch.setattr(settings, "google_client_id", "synthetic-client")
    monkeypatch.setattr(settings, "google_client_secret", "synthetic-secret")
    email = f"google-{secrets.token_hex(6)}@example.com"
    link_email = f"link-{secrets.token_hex(6)}@example.com"
    password = "Synthetic-link-password-2026"
    subject = secrets.token_hex(16)
    claims = {"sub": subject, "email": email, "email_verified": True, "name": "Synthetic Google User"}
    class Exchange:
        def raise_for_status(self): pass
        def json(self): return {"id_token": "synthetic-token"}
    class Client:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def post(self, *args, **kwargs): return Exchange()
    monkeypatch.setattr(google_auth, "httpx", SimpleNamespace(AsyncClient=Client, HTTPError=httpx.HTTPError))
    monkeypatch.setattr(google_auth, "verify_identity", lambda *args: claims)
    transport = httpx.ASGITransport(app=app, client=("google-test-" + secrets.token_hex(4), 12345))
    headers = {"Origin": "http://localhost:5173"}
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=headers) as client:
        try:
            async def begin():
                start = await client.get("/api/v1/auth/google/start?remember=true")
                assert start.status_code == 303
                params = parse_qs(urlparse(start.headers["location"]).query)
                assert params["code_challenge_method"] == ["S256"]
                claims["nonce"] = params["nonce"][0]
                return params["state"][0]
            state = await begin()
            invalid = await client.get("/api/v1/auth/google/callback", params={"code": "test", "state": "wrong"})
            assert "google=error" in invalid.headers["location"]
            state = await begin()
            claims["nonce"] = "wrong-nonce"
            invalid = await client.get("/api/v1/auth/google/callback", params={"code": "test", "state": state})
            assert "google=error" in invalid.headers["location"]
            assert (await client.get("/api/v1/auth/me")).status_code == 401
            state = await begin()
            result = await client.get("/api/v1/auth/google/callback", params={"code": "test", "state": state})
            assert "google=otp" in result.headers["location"]
            from app.routes.google_auth import unseal
            google_context = unseal(client.cookies.get("finpass_google_otp"))
            completed = await client.post("/api/v1/auth/google/otp", json={"code": email_otp_code(google_context["token"])})
            assert completed.status_code == 200
            assert any("Max-Age=2592000" in value for value in completed.headers.get_list("set-cookie"))
            me = (await client.get("/api/v1/auth/me")).json()
            assert me["google_linked"]
            assert me["password_set"] is False
            import pyotp
            secret = pyotp.random_base32()
            async with Session() as db:
                user = (await db.execute(select(User).where(User.id == uuid.UUID(me["id"])))).scalar_one()
                user.mfa_secret = encrypt(secret)
                await db.commit()
            await client.post("/api/v1/auth/logout", json={})
            state = await begin()
            result = await client.get("/api/v1/auth/google/callback", params={"code": "test", "state": state})
            assert "google=otp" in result.headers["location"]
            assert (await client.get("/api/v1/auth/me")).status_code == 401
            google_context = unseal(client.cookies.get("finpass_google_otp"))
            otp_result = await client.post("/api/v1/auth/google/otp", json={"code": email_otp_code(google_context["token"])})
            assert otp_result.json()["mfa_token"] == "google"
            assert (await client.post("/api/v1/auth/google/mfa", json={"code": pyotp.TOTP(secret).now()})).status_code == 200
            assert (await client.get("/api/v1/auth/me")).status_code == 200
            await client.post("/api/v1/auth/logout", json={})
            reset_tokens = {}
            async def capture_reset(address, purpose, token):
                reset_tokens[(address, purpose)] = token
                return True
            monkeypatch.setattr(auth, "send_link", capture_reset)
            assert (await client.post("/api/v1/auth/forgot-password", json={"email": email})).status_code == 202
            new_password = "Synthetic-google-password-2026"
            assert (await client.post("/api/v1/auth/reset-password", json={"token": reset_tokens[(email, "reset")],
                "password": new_password, "confirm_password": new_password})).status_code == 200
            async with Session() as db:
                user = (await db.execute(select(User).where(User.email == email))).scalar_one()
                assert user.password_set and passwords.verify(new_password, user.password_hash)
            async with Session() as db:
                db.add(User(full_name="Synthetic Link User", email=link_email, phone="+12025550123",
                            password_hash=passwords.hash(password), verified=True))
                await db.commit()
            assert (await password_login(client, "/api/v1/auth/login", json={"email": link_email, "password": password})).status_code == 200
            assert (await client.post("/api/v1/auth/google/link", json={"password": "wrong"})).status_code == 400
            link = await client.post("/api/v1/auth/google/link", json={"password": password})
            params = parse_qs(urlparse(link.json()["authorization_url"]).query)
            claims.update(sub=secrets.token_hex(16), email=link_email, nonce=params["nonce"][0])
            result = await client.get("/api/v1/auth/google/callback", params={"code": "test", "state": params["state"][0]})
            assert "/settings?google=linked" in result.headers["location"]
            assert (await client.get("/api/v1/auth/me")).json()["google_linked"]
        finally:
            async with Session() as db:
                await db.execute(delete(User).where(User.email.in_([email, link_email])))
                await db.commit()
            await engine.dispose()

@pytest.mark.parametrize("category,key,value", [
    ("bank", "closing_balance", "18450.00"),
    ("loan", "emi_amount", "2400.00"),
    ("life_insurance", "renewal_date", "2027-04-15"),
    ("fixed_deposit", "maturity_date", "2027-07-01"),
    ("mutual_fund", "value", "8200.00"),
    ("recurring", "due_date", "2027-01-12"),
])
def test_extraction_schema_preserves_missing_and_references(category, key, value):
    raw = {"category": category, "fields": [{"key": key, "value": value, "page": 1, "confidence": 0.8}]}
    pdf = fitz.open()
    pdf.new_page().insert_text((72, 72), f"Synthetic {category} statement\n{key}: {value}")
    content = pdf.tobytes()
    pdf.close()
    pages = intelligence.extract_pages(content, "application/pdf")
    assert len(pages) == 1 and value in pages[0]
    result = intelligence.validate_extraction(raw, 1).model_dump()
    result = intelligence.attach_text_matches(result, pages)
    assert next(f for f in result["fields"] if f["key"] == key)["text_match"] is True
    assert all(f["value"] is None for f in result["fields"] if f["key"] != key)
    with pytest.raises(ValueError):
        intelligence.validate_extraction({"category": category, "fields": [
            {"key": key, "value": value, "page": 2, "confidence": 0.8}]}, 1)

def test_loan_provenance_requires_matching_source_and_type():
    from types import SimpleNamespace
    from decimal import Decimal
    from app.routes.records import RecordInput, matches_ai_record
    fields = [{"key": k, "value": v, "text_match": True} for k, v in {
        "lender": "Cedar Lending", "loan_type": "Home loan", "outstanding_balance": "126000",
        "emi_amount": "2400", "repayment_date": "2027-04-15", "currency": "USD"}.items()]
    doc = SimpleNamespace(extraction={"original": {"category": "loan", "fields": fields},
                                      "reviewed": {"category": "loan", "fields": fields}})
    body = RecordInput(category="home_loan", name="Cedar Lending", amount=Decimal("126000"),
                       payment_amount=Decimal("2400"), due_date="2027-04-15", currency="USD")
    assert matches_ai_record(body, doc)
    assert not matches_ai_record(body.model_copy(update={"payment_amount": Decimal("2500")}), doc)
    fields[1]["text_match"] = False
    assert not matches_ai_record(body, doc)

@pytest.mark.asyncio
async def test_dependency_map_isolation_and_cascade():
    emails = [f"map-{secrets.token_hex(6)}@example.com" for _ in range(2)]
    password = "Synthetic-map-password-2026"
    async with Session() as db:
        for email in emails:
            db.add(User(full_name="Synthetic Map User", email=email, phone="+12025550123",
                        password_hash=passwords.hash(password), verified=True))
        await db.commit()
    transport = httpx.ASGITransport(app=app, client=("map-test-" + secrets.token_hex(4), 12345))
    headers = {"Origin": "http://localhost:5173"}
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=headers) as a, \
                   httpx.AsyncClient(transport=transport, base_url="http://test", headers=headers) as b:
            for client, email in zip((a, b), emails):
                assert (await password_login(client, "/api/v1/auth/login", json={"email": email, "password": password})).status_code == 200
            record = {"category": "bank_account", "name": "Synthetic checking", "amount": "1000", "currency": "USD"}
            ar = (await a.post("/api/v1/records", json=record)).json()["id"]
            br = (await b.post("/api/v1/records", json=record)).json()["id"]
            for payload in ("'); DROP TABLE users; --", "<img src=x onerror=alert(1)>"):
                injected = await a.post("/api/v1/records", json={**record, "name": payload})
                assert injected.status_code == 201 and injected.json()["name"] == payload
            assert (await a.get("/api/v1/auth/me")).status_code == 200
            ob = await a.post("/api/v1/obligations", json={"name": "Synthetic EMI", "category": "emi",
                "due": now().date().isoformat(), "currency": "USD"})
            oid = ob.json()["id"]
            body = {"source": {"kind": "record", "id": ar}, "target": {"kind": "obligation", "id": oid},
                    "label": "Funds repayment"}
            assert (await b.post("/api/v1/dependencies", json=body)).status_code == 404
            assert (await a.post("/api/v1/dependencies", json={**body, "target": {"kind": "record", "id": br}})).status_code == 404
            created = await a.post("/api/v1/dependencies", json=body)
            assert created.status_code == 201
            lid = created.json()["id"]
            assert (await a.post("/api/v1/dependencies", json=body)).status_code == 409
            assert (await b.get("/api/v1/dependencies")).json()["links"] == []
            assert (await b.delete("/api/v1/dependencies/" + lid)).status_code == 404
            assert (await a.put("/api/v1/dependencies/" + lid, json={**body, "label": "Repayment source"})).status_code == 200
            assert (await a.get("/api/v1/dependencies")).json()["links"][0]["label"] == "Repayment source"
            assert (await a.delete("/api/v1/obligations/" + oid)).status_code == 200
            assert (await a.get("/api/v1/dependencies")).json()["links"] == []
    finally:
        async with Session() as db:
            await db.execute(delete(User).where(User.email.in_(emails)))
            await db.commit()
        await engine.dispose()

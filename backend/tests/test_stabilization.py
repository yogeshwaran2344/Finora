"""Local transport and failure-path checks. No external services are contacted."""
import io
import asyncio
import json
import secrets
import shutil
import socket
import ssl
import threading
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address

import httpx
import pymupdf as fitz
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from PIL import Image, ImageDraw, ImageFont

from app.config import get_settings
from app.services import intelligence, security


def test_gmail_setup_uses_starttls_and_private_local_file(monkeypatch, tmp_path):
    from dotenv import dotenv_values
    from scripts import configure_gmail
    calls = []
    class SMTP:
        def __init__(self, host, port, timeout):
            calls.append(("connect", host, port))
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def starttls(self, context): calls.append(("tls",))
        def login(self, address, password): calls.append(("login", address))
    monkeypatch.setattr(configure_gmail, "__file__", str(tmp_path / "scripts" / "configure_gmail.py"))
    monkeypatch.setattr(configure_gmail.smtplib, "SMTP", SMTP)
    configure_gmail.configure_sender("synthetic@example.com", "abcdefghijklmnop")
    assert calls == [("connect", "smtp.gmail.com", 587), ("tls",), ("login", "synthetic@example.com")]
    settings = dotenv_values(tmp_path / ".env.local")
    assert settings["SMTP_PORT"] == "587" and settings["SMTP_STARTTLS"] == "true"
    assert settings["DEV_MAILBOX_DIR"] == ""


def test_registration_accepts_indian_and_international_phone_numbers():
    from app.routes.auth import Register
    from pydantic import ValidationError
    data = dict(full_name="Synthetic User", email="synthetic@example.com",
                password="Synthetic-password-123", confirm_password="Synthetic-password-123")
    assert Register(**data, phone="98765 43210").phone == "+919876543210"
    assert Register(**data, phone="+1 (202) 555-0123").phone == "+12025550123"
    with pytest.raises(ValidationError):
        Register(**data, phone="12345")


@pytest.mark.asyncio
async def test_development_mailbox_captures_verification_without_smtp(monkeypatch, tmp_path):
    from email import policy
    from email.parser import BytesParser
    settings = get_settings()
    monkeypatch.setattr(settings, "dev_mailbox_dir", str(tmp_path))
    assert await security.send_link("synthetic@example.com", "verify", "synthetic-token")
    files = list(tmp_path.glob("*.eml"))
    assert len(files) == 1
    message = BytesParser(policy=policy.default).parsebytes(files[0].read_bytes())
    assert message["To"] == "synthetic@example.com"
    assert "/verify#token=synthetic-token" in message.get_content()


@pytest.mark.asyncio
async def test_mail_failure_does_not_log_secrets(monkeypatch, caplog):
    def fail(*_):
        raise OSError("sensitive-token-and-address")
    monkeypatch.setattr(security, "send_mail_sync", fail)
    assert not await security.send_link("synthetic@example.com", "verify", "secret-token")
    assert "Authentication mail delivery failed (OSError)" in caplog.text
    assert "secret-token" not in caplog.text and "sensitive-token" not in caplog.text


@pytest.mark.asyncio
async def test_concurrent_sensitive_actions_cannot_reuse_totp():
    import pyotp
    from sqlalchemy import delete
    from app.db import Session, engine
    from app.main import app
    from app.models import User, LoginSession, now
    secret = pyotp.random_base32()
    token = secrets.token_urlsafe(48)
    async with Session() as db:
        user = User(full_name="Synthetic MFA", email=secrets.token_hex(12)+"@example.com",
                    phone="+12025550123", password_hash=security.passwords.hash("Synthetic-password-123"),
                    verified=True, mfa_secret=security.encrypt(secret))
        db.add(user)
        await db.flush()
        uid = user.id
        db.add(LoginSession(user_id=uid, digest=security.digest(token), expires_at=now()+timedelta(hours=1)))
        await db.commit()
    try:
        transport = httpx.ASGITransport(app=app, client=("synthetic-mfa-test", 1234))
        async with httpx.AsyncClient(transport=transport, base_url="http://test",
                headers={"Origin": "http://localhost:5173"}, cookies={"finpass_session": token}) as client:
            body = {"password": "Synthetic-password-123", "code": pyotp.TOTP(secret).now()}
            responses = await asyncio.gather(*(client.post("/api/v1/continuity/qr", json=body) for _ in range(2)))
            assert sorted(r.status_code for r in responses) == [200, 403]
    finally:
        async with Session() as db:
            await db.execute(delete(User).where(User.id == uid))
            await db.commit()
        await engine.dispose()


def synthetic_scan():
    image = Image.new("RGB", (900, 220), "white")
    ImageDraw.Draw(image).text((35, 65), "Balance 12345 USD", fill="black",
                               font=ImageFont.load_default(size=48))
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def test_scanned_pdf_uses_ocr_and_propagates_failure(monkeypatch):
    with fitz.open() as pdf:
        page = pdf.new_page()
        page.insert_image(fitz.Rect(30, 30, 560, 160), stream=synthetic_scan())
        data = pdf.tobytes()
    calls = []
    def ocr(image, timeout):
        calls.append((image.size, timeout))
        return "Balance 12345 USD"
    monkeypatch.setattr(intelligence.pytesseract, "image_to_string", ocr)
    assert intelligence.extract_pages(data, "application/pdf") == ["Balance 12345 USD"]
    assert len(calls) == 1 and calls[0][1] == 30
    def fail(*args, **kwargs):
        raise RuntimeError("synthetic OCR failure")
    monkeypatch.setattr(intelligence.pytesseract, "image_to_string", fail)
    with pytest.raises(RuntimeError):
        intelligence.extract_pages(synthetic_scan(), "image/png")


def test_provider_transport_validates_output(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "openai_api_key", "synthetic-key")
    monkeypatch.setattr(settings, "openai_model", "synthetic-model")
    real_client = httpx.Client
    def respond(request):
        assert request.headers["authorization"] == "Bearer synthetic-key"
        body = json.loads(request.content)
        assert body["model"] == "synthetic-model"
        content = {"category": "bank", "fields": [
            {"key": "closing_balance", "value": "12345", "page": 1, "confidence": .8}]}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(content)}}]})
    monkeypatch.setattr(intelligence.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(respond), **kw))
    result = intelligence.call_llm(["Balance 12345 USD"])
    assert next(f for f in result["fields"] if f["key"] == "bank_name")["value"] is None
    def malformed(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"category":"bank","fields":[{"key":"closing_balance","value":"-oops","page":1,"confidence":0.8}]}'}}]})
    monkeypatch.setattr(intelligence.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(malformed), **kw))
    with pytest.raises(ValueError):
        intelligence.call_llm(["Balance 12345 USD"])


def test_smtp_starttls_with_verified_local_certificate(monkeypatch, tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    stamp = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(stamp-timedelta(minutes=5))
            .not_valid_after(stamp+timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]), critical=False)
            .sign(key, hashes.SHA256()))
    cert_path, key_path = tmp_path / "cert.pem", tmp_path / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(cert_path, key_path)
    client_ctx = ssl.create_default_context(cafile=str(cert_path))
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    listener.settimeout(10)
    received, errors = [], []
    def serve():
        try:
            conn, _ = listener.accept()
            conn.settimeout(10)
            conn.sendall(b"220 local test SMTP\r\n")
            stream = conn.makefile("rb")
            while True:
                line = stream.readline().upper()
                if not line: break
                if line.startswith(b"EHLO"):
                    conn.sendall(b"250-localhost\r\n250 STARTTLS\r\n")
                elif line.startswith(b"STARTTLS"):
                    conn.sendall(b"220 ready\r\n")
                    stream.close()
                    conn = server_ctx.wrap_socket(conn, server_side=True)
                    stream = conn.makefile("rb")
                elif line.startswith(b"DATA"):
                    conn.sendall(b"354 send data\r\n")
                    while True:
                        part = stream.readline()
                        if part == b".\r\n" or not part: break
                        received.append(part)
                    conn.sendall(b"250 accepted\r\n")
                elif line.startswith(b"QUIT"):
                    conn.sendall(b"221 bye\r\n")
                    break
                else:
                    conn.sendall(b"250 ok\r\n")
            stream.close()
            conn.close()
        except Exception as exc:
            errors.append(exc)
        finally:
            listener.close()
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    settings = get_settings()
    for key_name, value in {"smtp_host": "127.0.0.1", "smtp_port": listener.getsockname()[1],
                            "smtp_starttls": True, "smtp_username": "", "smtp_password": ""}.items():
        monkeypatch.setattr(settings, key_name, value)
    monkeypatch.setattr(security.ssl, "create_default_context", lambda: client_ctx)
    security.send_mail_sync("synthetic@example.com", "Synthetic verification", "Synthetic link only")
    thread.join(12)
    assert not thread.is_alive() and not errors
    assert b"Synthetic link only" in b"".join(received)


def test_real_ocr_when_tesseract_available():
    if not shutil.which("tesseract"):
        pytest.skip("Tesseract executable unavailable")
    assert "12345" in intelligence.extract_pages(synthetic_scan(), "image/png")[0]


def test_qr_decode_when_decoder_available():
    decoder = pytest.importorskip("zxingcpp", reason="Optional QR decoder unavailable")
    import qrcode
    url = "https://example.com/emergency-request#code=synthetic-test-only"
    image = qrcode.make(url).get_image()
    scanned = decoder.read_barcode(image)
    assert scanned and scanned.text == url

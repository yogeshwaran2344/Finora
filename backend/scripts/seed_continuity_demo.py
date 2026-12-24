"""Create two verified synthetic accounts for a local demonstration."""
import asyncio
import getpass
import hashlib
import uuid
from datetime import timedelta
from cryptography.fernet import Fernet
import pymupdf
from sqlalchemy import select
from app.config import get_settings
from app.db import Session, engine
from app.models import User, FinancialRecord, Document, now
from app.continuity_models import Obligation
from app.legacy_models import DocumentVersion
from app.routes.records import RecordInput, values
from app.services.security import passwords

async def main():
    if get_settings().environment != "development":
        raise SystemExit("Development only.")
    emails = ["owner@finpass.example", "contact@finpass.example"]
    secrets = []
    for email in emails:
        password = getpass.getpass(f"Password for {email} (12+ characters): ")
        if len(password) < 12 or len(password) > 128 or password != getpass.getpass("Confirm: "):
            raise SystemExit("Invalid password.")
        secrets.append(passwords.hash(password))
    async with Session() as db:
        if (await db.execute(select(User).where(User.email.in_(emails)))).scalars().first():
            raise SystemExit("Demo accounts already exist. No changes made.")
        users = [User(full_name=name, email=email, phone=phone, password_hash=pw, verified=True)
                 for name, email, phone, pw in zip(["Demo Owner", "Demo Contact"], emails,
                     ["+12025550101", "+12025550102"], secrets)]
        db.add_all(users)
        await db.flush()
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), "SYNTHETIC DEMO STATEMENT\nExample Bank\nClosing balance 2500 USD")
            content = pdf.tobytes()
        settings = get_settings()
        settings.storage_path.mkdir(parents=True, exist_ok=True)
        key = uuid.uuid4().hex + ".enc"
        path = settings.storage_path / key
        path.write_bytes(Fernet(settings.encryption_key.encode()).encrypt(content))
        doc = Document(user_id=users[0].id, filename="synthetic-statement.pdf", mime="application/pdf",
            storage_key=key, category="bank", status="awaiting_extraction")
        db.add(doc)
        await db.flush()
        db.add(DocumentVersion(document_id=doc.id, owner_id=users[0].id, version=1,
            sha256=hashlib.sha256(content).hexdigest(), storage_key=key, mime=doc.mime,
            status=doc.status, source="synthetic_demo"))
        bank = RecordInput(category="bank_account", name="Example Bank", amount="2500", currency="USD")
        insurance = RecordInput(category="health_insurance", name="Synthetic health policy", currency="USD")
        db.add(FinancialRecord(user_id=users[0].id, document_id=doc.id, source="document_supported", **values(bank)))
        db.add(FinancialRecord(user_id=users[0].id, source="manual", **values(insurance)))
        db.add(Obligation(owner_id=users[0].id, name="Synthetic home EMI", category="emi",
            due=(now().date()+timedelta(days=5)).isoformat(), amount="1200", currency="USD",
            recurrence="monthly", lead_days=7, active=True, document_id=doc.id))
        try:
            await db.commit()
        except Exception:
            path.unlink(missing_ok=True)
            raise
    await engine.dispose()
    print("Created two synthetic accounts, sample records, a private PDF and an obligation. Invite the contact from the owner workspace.")

if __name__ == "__main__":
    asyncio.run(main())

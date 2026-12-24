"""Create and remove isolated, synthetic demo workspaces."""
import asyncio
import hashlib
import re
import secrets
import uuid
from datetime import timedelta
import pymupdf
from cryptography.fernet import Fernet
from sqlalchemy import select, delete
from fastapi import HTTPException
from app.config import get_settings
from app.models import User, Document, FinancialRecord, now
from app.continuity_models import Contact, EmergencyCode, Obligation
from app.legacy_models import DocumentVersion, LegacyGrant, InstitutionContact
from app.demo_models import DemoRun
from app.routes.records import RecordInput, values
from app.services.security import passwords, encrypt, digest
from app.services.provenance import selected_digest

async def seed(db):
    secret = secrets.token_urlsafe(32)
    hashed = await asyncio.to_thread(passwords.hash, secret)
    suffix = uuid.uuid4().hex
    users = [User(full_name=name, email=f"{slug}-{suffix}@demo.invalid", phone=phone,
                  password_hash=hashed, verified=True, is_demo=True)
             for name, slug, phone in [("Maya Rao", "owner", "+12025550101"),
                 ("Arjun Rao", "contact", "+12025550102"), ("Leena Rao", "alternate", "+12025550103")]]
    db.add_all(users)
    await db.flush()
    owner, contact, alternate = users
    run = DemoRun(owner_id=owner.id, contact_id=contact.id, second_contact_id=alternate.id,
                  encrypted_password=encrypt(secret), expires_at=now()+timedelta(hours=2))
    db.add(run)
    settings = get_settings()
    settings.storage_path.mkdir(parents=True, exist_ok=True)
    paths = []
    docs, versions = [], []
    samples = [
        (owner, "checking-statement.pdf", "bank", "Harbor Community Bank\nChecking ending 4821\nClosing balance INR 284,500.00"),
        (owner, "home-loan.pdf", "loan", "Cedar Home Lending\nHome loan outstanding INR 6,400,000\nMonthly EMI INR 56,000"),
        (owner, "life-policy.pdf", "life_insurance", "Evergreen Life Assurance\nPolicy ending 7724\nCoverage INR 10,000,000\nNominee Arjun Rao"),
        (contact, "synthetic-identity-evidence.pdf", "other", "Synthetic identity evidence for Arjun Rao\nDemo review only"),
    ]
    try:
        for person, filename, category, text in samples:
            with pymupdf.open() as pdf:
                pdf.new_page().insert_text((72, 72), "SYNTHETIC DEMO DOCUMENT\n" + text)
                content = pdf.tobytes()
            key = uuid.uuid4().hex + ".enc"
            path = settings.storage_path / key
            await asyncio.to_thread(path.write_bytes, Fernet(settings.encryption_key.encode()).encrypt(content))
            paths.append(path)
            doc = Document(user_id=person.id, filename=filename, mime="application/pdf",
                           storage_key=key, category=category, status="awaiting_extraction")
            if filename == "checking-statement.pdf":
                doc.status = "needs_review"
                doc.extraction = {"category":"bank", "fields":[
                    {"key":"bank_name","value":"Harbor Community Bank","page":1,"confidence":None},
                    {"key":"closing_balance","value":"284500","page":1,"confidence":None},
                    {"key":"currency","value":"INR","page":1,"confidence":None}]}
            if filename == "life-policy.pdf":
                doc.status = "user_reviewed"
                doc.extraction = {"original":{}, "reviewed":{"category":"life_insurance","fields":[
                    {"key":"nominee","value":"Arjun Rao","page":1,"confidence":None}]}}
            db.add(doc)
            await db.flush()
            version = DocumentVersion(document_id=doc.id, owner_id=person.id, version=1,
                sha256=hashlib.sha256(content).hexdigest(), storage_key=key, mime=doc.mime,
                source="synthetic_demo", status=doc.status)
            db.add(version)
            await db.flush()
            docs.append(doc); versions.append(version)
        specs = [
            ("bank_account", "Harbor Checking", "284500", "4821", 0),
            ("bank_account", "Harbor Savings", "732000", "1906", None),
            ("home_loan", "Cedar Home Loan", "6400000", "6302", 1),
            ("life_insurance", "Evergreen Life Policy", "10000000", "7724", 2),
            ("mutual_fund", "Summit Growth Fund", "1875000", "2251", None),
        ]
        records = []
        for category, name, amount, reference, index in specs:
            body = RecordInput(category=category, name=name, amount=amount, currency="INR", reference_last_four=reference)
            row = FinancialRecord(user_id=owner.id, source="document_supported" if index is not None else "manual",
                document_id=docs[index].id if index is not None else None,
                document_version_id=versions[index].id if index is not None else None, **values(body))
            db.add(row); records.append(row)
        obligations = [
            Obligation(owner_id=owner.id, name="Cedar home loan EMI", category="emi", amount="56000",
                currency="INR", due=(now().date()+timedelta(days=5)).isoformat(), recurrence="monthly",
                lead_days=7, document_id=docs[1].id),
            Obligation(owner_id=owner.id, name="Evergreen life renewal", category="insurance", amount="24000",
                currency="INR", due=(now().date()+timedelta(days=12)).isoformat(), recurrence="yearly",
                lead_days=14, document_id=docs[2].id)]
        db.add_all(obligations)
        await db.flush()
        for row, institution in [(records[0],"Harbor Community Bank"), (records[2],"Cedar Home Lending"),
                                 (records[3],"Evergreen Life Assurance")]:
            db.add(InstitutionContact(owner_id=owner.id, record_id=row.id, name=institution,
                website="https://example.com", phone="+12025550100"))
        db.add(Contact(owner_id=owner.id, member_id=contact.id, name=contact.full_name, email=contact.email,
            phone=contact.phone, relationship="Sibling", active=True, policy={"categories":["insurance","obligations"],
            "document_ids":[], "obligation_ids":[], "minutes":15, "emergency_only":True}))
        db.add(Contact(owner_id=owner.id, member_id=alternate.id, name=alternate.full_name, email=alternate.email,
            phone=alternate.phone, relationship="Sibling", active=True, policy={"categories":["assets"],
            "document_ids":[], "obligation_ids":[], "minutes":15, "emergency_only":True}))
        await db.flush()
        # IDs are assigned during flush.
        first = (await db.execute(select(Contact).where(Contact.owner_id == owner.id, Contact.member_id == contact.id))).scalar_one()
        first.policy = {**first.policy, "obligation_ids":[str(o.id) for o in obligations]}
        qr = secrets.token_urlsafe(32)
        db.add(EmergencyCode(owner_id=owner.id, digest=digest(qr), encrypted=encrypt(qr)))
        scope = {"records":[str(r.id) for r in records], "documents":[str(d.id) for d in docs[:3]],
                 "obligations":[str(o.id) for o in obligations],
                 "document_versions":{str(d.id):str(v.id) for d,v in zip(docs[:3], versions[:3])}}
        scope["selected_digest"] = await selected_digest(db, owner.id, [r.id for r in records], [o.id for o in obligations])
        db.add(LegacyGrant(owner_id=owner.id, requester_id=contact.id, reviewer_id=owner.id,
                           scope=scope, expires_at=run.expires_at))
        await db.flush()
        return run, users, paths
    except Exception:
        for path in paths: await asyncio.to_thread(path.unlink, missing_ok=True)
        raise

async def purge(db, run):
    ids = [run.owner_id, run.contact_id, run.second_contact_id]
    users = (await db.execute(select(User).where(User.id.in_(ids), User.is_demo.is_(True)))).scalars().all()
    if len(users) != 3:
        raise HTTPException(409, "Demo workspace cannot be safely reset")
    keys = (await db.execute(select(DocumentVersion.storage_key).where(DocumentVersion.owner_id.in_(ids)))).scalars().all()
    await db.delete(run)
    await db.flush()
    await db.execute(delete(User).where(User.id.in_(ids), User.is_demo.is_(True)))
    return [get_settings().storage_path / key for key in keys if re.fullmatch(r"[a-f0-9]{32}\.enc", key)]

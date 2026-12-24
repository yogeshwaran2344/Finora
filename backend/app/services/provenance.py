"""Deterministic provenance and disclosure fingerprints."""
import hashlib
import json
from sqlalchemy import select
from app.models import FinancialRecord, Document
from app.continuity_models import Obligation

def digest_scope(records=(), obligations=(), documents=()):
    payload = {
        "records": sorted([(str(r.id), r.category, r.name, r.amount, r.currency, r.due_date,
            r.details, r.source, str(r.document_id), str(r.document_version_id), r.updated_at) for r in records]),
        "obligations": sorted([(str(o.id), o.name, o.category, o.due, o.amount, o.currency,
            o.recurrence, o.active, o.revision, str(o.document_id)) for o in obligations]),
        "documents": sorted([(str(d.id), d.filename, d.category, d.storage_key) for d in documents]),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()

async def selected_digest(db, owner, record_ids, obligation_ids):
    records = (await db.execute(select(FinancialRecord).where(FinancialRecord.user_id == owner,
        FinancialRecord.id.in_(record_ids)).order_by(FinancialRecord.id).with_for_update())).scalars().all()
    obligations = (await db.execute(select(Obligation).where(Obligation.owner_id == owner,
        Obligation.id.in_(obligation_ids)).order_by(Obligation.id).with_for_update())).scalars().all()
    return digest_scope(records, obligations)

async def emergency_digest(db, contact, categories, capture=False):
    from app.routes.records import ASSETS, LIABILITIES, INSURANCE
    types = set()
    if "assets" in categories: types |= ASSETS
    if "loans" in categories: types |= LIABILITIES
    if "insurance" in categories: types |= INSURANCE
    if "investments" in categories: types |= {"investment", "mutual_fund", "other_investment", "fixed_deposit"}
    records = (await db.execute(select(FinancialRecord).where(FinancialRecord.user_id == contact.owner_id,
        FinancialRecord.category.in_(types)).order_by(FinancialRecord.id).with_for_update())).scalars().all()
    obs_ids = (contact.policy or {}).get("obligation_ids", []) if "obligations" in categories else []
    doc_ids = (contact.policy or {}).get("document_ids", []) if set(categories) & {"documents", "emergency_documents"} else []
    import uuid
    obligations = (await db.execute(select(Obligation).where(Obligation.owner_id == contact.owner_id,
        Obligation.id.in_([uuid.UUID(x) for x in obs_ids])).order_by(Obligation.id).with_for_update())).scalars().all()
    documents = (await db.execute(select(Document).where(Document.user_id == contact.owner_id,
        Document.id.in_([uuid.UUID(x) for x in doc_ids])).order_by(Document.id))).scalars().all()
    digest = digest_scope(records, obligations, documents)
    return (digest, [str(r.id) for r in records]) if capture else digest

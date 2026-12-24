import hashlib
import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.db import get_db
from app.deps import require_user
from app.models import FinancialRecord, Document, now
from app.routes.documents import owned_document, ensure_versions
from app.services.security import audit

router = APIRouter(prefix="/records", tags=["financial records"])
RecordCategory = Literal["bank_account", "fixed_deposit", "investment", "other_asset", "personal_loan",
    "home_loan", "vehicle_loan", "credit", "health_insurance", "life_insurance", "other_insurance",
    "mutual_fund", "other_investment", "recurring"]
ASSETS = {"bank_account", "fixed_deposit", "investment", "other_asset", "mutual_fund", "other_investment"}
LIABILITIES = {"personal_loan", "home_loan", "vehicle_loan", "credit"}
INSURANCE = {"health_insurance", "life_insurance", "other_insurance"}

class RecordInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    category: RecordCategory
    name: str = Field(min_length=2, max_length=160)
    amount: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    payment_amount: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    currency: Literal["USD", "INR", "EUR", "GBP", "CAD", "AUD"] = "INR"
    due_date: date | None = None
    active: bool = True
    reference_last_four: str = Field(default="", pattern=r"^[A-Za-z0-9]{0,4}$")
    notes: str = Field(default="", max_length=1000)

def fingerprint(body):
    raw = "|".join([body.category, " ".join(body.name.lower().split()), body.currency, body.reference_last_four.lower()])
    return hashlib.sha256(raw.encode()).hexdigest()

def values(body):
    return {"category": body.category, "name": body.name, "amount": str(body.amount) if body.amount is not None else None,
            "currency": body.currency, "due_date": body.due_date.isoformat() if body.due_date else None,
            "details": {"payment_amount": str(body.payment_amount) if body.payment_amount is not None else None,
                        "active": body.active, "reference_last_four": body.reference_last_four, "notes": body.notes},
            "fingerprint": fingerprint(body)}

def view(row):
    return {"id": str(row.id), "document_id": str(row.document_id) if row.document_id else None,
            "document_version_id": str(row.document_version_id) if row.document_version_id else None,
            "category": row.category, "name": row.name, "amount": row.amount, "currency": row.currency,
            "due_date": row.due_date, **row.details, "source": row.source, "updated_at": row.updated_at}

def matches_ai_record(body, doc):
    """Only label values AI-extracted when they match both original and reviewed output."""
    extraction = doc.extraction or {}
    original, reviewed = extraction.get("original") or {}, extraction.get("reviewed") or {}
    category = reviewed.get("category")
    mapping = {
        "bank": ("bank_account", "bank_name", "closing_balance", None, None, "account_last_four"),
        "fixed_deposit": ("fixed_deposit", "institution", "principal_amount", None, "maturity_date", None),
        "mutual_fund": ("mutual_fund", "fund_name", "value", None, None, None),
        "investment": ("investment", "institution", "value", None, None, None),
        "health_insurance": ("health_insurance", "insurer", "coverage_amount", "premium", "renewal_date", "policy_last_four"),
        "life_insurance": ("life_insurance", "insurer", "coverage_amount", "premium", "renewal_date", "policy_last_four"),
        "insurance": ("other_insurance", "insurer", "coverage_amount", "premium", "renewal_date", "policy_last_four"),
        "recurring": ("recurring", "payee", "amount", None, "due_date", None),
        "loan": (None, "lender", "outstanding_balance", "emi_amount", "repayment_date", None),
    }
    if category not in mapping or original.get("category") != category or body.notes or not body.active:
        return False
    target, name, amount, payment, due, reference = mapping[category]
    a = {f["key"]: f.get("value") for f in original.get("fields", [])}
    b = {f["key"]: f.get("value") for f in reviewed.get("fields", [])}
    matches = {f["key"]: f.get("text_match") for f in original.get("fields", [])}
    if category == "loan":
        loan_types = {"personal loan": "personal_loan", "home loan": "home_loan", "mortgage": "home_loan",
                      "vehicle loan": "vehicle_loan", "car loan": "vehicle_loan"}
        loan_type = (b.get("loan_type") or "").strip().lower()
        target = loan_types.get(loan_type)
        if not target or a.get("loan_type") != b.get("loan_type") or matches.get("loan_type") is not True:
            return False
    keys = [k for k in (name, amount, payment, due, reference, "currency") if k]
    if (any(a.get(k) != b.get(k) or (b.get(k) is not None and matches.get(k) is not True) for k in keys)
        or not b.get(name) or not b.get("currency")):
        return False
    try:
        num = lambda k: Decimal(b[k]) if k and b.get(k) is not None else None
        return (body.category == target and body.name == b[name] and body.amount == num(amount)
            and body.payment_amount == num(payment) and (body.due_date.isoformat() if body.due_date else None) == (b.get(due) if due else None)
            and body.currency == b["currency"] and body.reference_last_four == (b.get(reference) or "" if reference else ""))
    except (ValueError, ArithmeticError):
        return False

async def owned_record(db, record_id, user_id):
    row = (await db.execute(select(FinancialRecord).where(FinancialRecord.id == record_id,
           FinancialRecord.user_id == user_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(404, "Record not found")
    return row

async def save(db):
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "A matching record already exists") from None

@router.get("")
async def list_records(user=Depends(require_user), db=Depends(get_db)):
    rows = (await db.execute(select(FinancialRecord).where(FinancialRecord.user_id == user.id)
                             .order_by(FinancialRecord.updated_at.desc()))).scalars().all()
    return [view(row) for row in rows]

@router.post("", status_code=201)
async def create(body: RecordInput, user=Depends(require_user), db=Depends(get_db)):
    row = FinancialRecord(user_id=user.id, source="manual", **values(body))
    db.add(row)
    audit(db, user.id, "record.created")
    await save(db)
    return view(row)

@router.post("/from-document/{doc_id}", status_code=201)
async def create_from_document(doc_id: uuid.UUID, body: RecordInput, user=Depends(require_user), db=Depends(get_db)):
    doc = await owned_document(db, doc_id, user.id, lock=True)
    if doc.status != "user_reviewed":
        raise HTTPException(409, "Review the extraction before creating a record")
    version = (await ensure_versions(db, doc))[-1]
    source = "ai_extracted" if matches_ai_record(body, doc) else "document_supported"
    row = FinancialRecord(user_id=user.id, document_id=doc.id, document_version_id=version.id, source=source, **values(body))
    db.add(row)
    audit(db, user.id, "record.created_from_document")
    await save(db)
    return view(row)

@router.post("/supported-by/{doc_id}", status_code=201)
async def create_supported(doc_id: uuid.UUID, body: RecordInput, user=Depends(require_user), db=Depends(get_db)):
    doc = await owned_document(db, doc_id, user.id, lock=True)
    version = (await ensure_versions(db, doc))[-1]
    row = FinancialRecord(user_id=user.id, document_id=doc.id, document_version_id=version.id,
                          source="document_supported", **values(body))
    db.add(row)
    audit(db, user.id, "record.created_with_document")
    await save(db)
    return view(row)

@router.put("/{record_id}")
async def update(record_id: uuid.UUID, body: RecordInput, user=Depends(require_user), db=Depends(get_db)):
    row = await owned_record(db, record_id, user.id)
    if row.source == "ai_extracted" and any(getattr(row, k) != v for k, v in values(body).items()):
        row.source = "document_supported"
    for key, value in values(body).items():
        setattr(row, key, value)
    audit(db, user.id, "record.updated")
    await save(db)
    return view(row)

@router.delete("/{record_id}")
async def remove(record_id: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    row = await owned_record(db, record_id, user.id)
    await db.delete(row)
    audit(db, user.id, "record.deleted")
    await db.commit()
    return {"message": "Record deleted"}

@router.get("/summary/dashboard")
async def summary(user=Depends(require_user), db=Depends(get_db)):
    from app.continuity_models import Obligation
    from app.services.obligations import occurrences
    rows = (await db.execute(select(FinancialRecord).where(FinancialRecord.user_id == user.id))).scalars().all()
    documents = (await db.execute(select(Document).where(Document.user_id == user.id)
                                   .order_by(Document.created_at.desc()).limit(5))).scalars().all()
    totals = {}
    for row in rows:
        if not row.details.get("active", True):
            continue
        group = totals.setdefault(row.currency, {"assets": Decimal(0), "liabilities": Decimal(0), "insurance": 0,
            "active_liabilities": 0, "allocation": {}, "assets_complete": True, "liabilities_complete": True})
        amount = Decimal(row.amount or "0")
        if row.category in ASSETS:
            if row.amount is None:
                group["assets_complete"] = False
            group["assets"] += amount
            if row.amount is not None:
                group["allocation"][row.category] = group["allocation"].get(row.category, Decimal(0)) + amount
        if row.category in LIABILITIES:
            if row.amount is None:
                group["liabilities_complete"] = False
            group["liabilities"] += amount
            group["active_liabilities"] += 1
        if row.category in INSURANCE:
            group["insurance"] += 1
    for group in totals.values():
        group["net"] = group["assets"] - group["liabilities"] if group["assets_complete"] and group["liabilities_complete"] else None
        if not group["assets_complete"]:
            group["assets"] = None
        if not group["liabilities_complete"]:
            group["liabilities"] = None
    today = now().date()
    obligations = (await db.execute(select(Obligation).where(Obligation.owner_id == user.id,
        Obligation.active.is_(True)))).scalars()
    monitored = sorted([{"id": str(o.id), "name": o.name, "due_date": d.isoformat(),
        "payment_amount": o.amount, "currency": o.currency}
        for o in obligations for d in occurrences(o, today, today + timedelta(days=30))],
        key=lambda x: x["due_date"])[:5]
    upcoming = sorted([r for r in rows if r.due_date and r.due_date >= today.isoformat()
                       and r.details.get("active", True) and r.category in LIABILITIES | {"recurring"}],
                      key=lambda r: r.due_date)[:5]
    return {"currencies": totals,
            "insurance_count": sum(r.category in INSURANCE for r in rows),
            "active_liability_count": sum(r.category in LIABILITIES and r.details.get("active", True) for r in rows),
            "upcoming": [view(r) for r in upcoming], "monitor_upcoming": monitored,
            "documents": [{"id": str(d.id), "filename": d.filename, "category": d.category,
                           "status": d.status, "created_at": d.created_at} for d in documents]}

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select
from app.db import get_db
from app.deps import require_user
from app.models import Document, now
from app.continuity_models import Obligation, AccessAudit
from app.services.continuity import log
from app.services.obligations import occurrences, deliver
from app.routes.documents import owned_document

router = APIRouter(prefix="/obligations", tags=["obligations"])
Category = Literal["emi", "loan", "insurance", "maturity", "recurring", "other"]
class ObligationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=160)
    category: Category
    due: date
    amount: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    currency: Literal["USD", "INR", "EUR", "GBP", "CAD", "AUD"] = "INR"
    recurrence: Literal["once", "monthly", "quarterly", "yearly"] = "once"
    lead_days: int | None = Field(default=7, ge=0, le=90)
    document_id: uuid.UUID | None = None
    active: bool = True

def view(r):
    return {"id": str(r.id), "name": r.name, "category": r.category, "due": r.due, "amount": r.amount,
        "currency": r.currency, "recurrence": r.recurrence, "lead_days": r.lead_days,
        "document_id": str(r.document_id) if r.document_id else None, "active": r.active, "revision": r.revision}

async def owned(db, oid, uid):
    r = (await db.execute(select(Obligation).where(Obligation.id == oid, Obligation.owner_id == uid)
                          .with_for_update())).scalar_one_or_none()
    if not r:
        raise HTTPException(404, "Obligation not found")
    return r

async def assign(db, row, body, uid):
    if body.document_id:
        await owned_document(db, body.document_id, uid)
    for key, value in body.model_dump().items():
        setattr(row, key, value.isoformat() if isinstance(value, date) else str(value) if isinstance(value, Decimal) else value)

@router.get("")
async def listing(user=Depends(require_user), db=Depends(get_db)):
    await deliver(db, user.id)
    rows = (await db.execute(select(Obligation).where(Obligation.owner_id == user.id))).scalars()
    return [view(r) for r in rows]

@router.post("", status_code=201)
async def create(body: ObligationInput, user=Depends(require_user), db=Depends(get_db)):
    row = Obligation(owner_id=user.id)
    await assign(db, row, body, user.id)
    db.add(row)
    await db.flush()
    log(db, user.id, user.id, "obligation.created", obligation_id=str(row.id), snapshot=view(row))
    await db.commit()
    return view(row)

@router.put("/{oid}")
async def update(oid: uuid.UUID, body: ObligationInput, user=Depends(require_user), db=Depends(get_db)):
    row = await owned(db, oid, user.id)
    before = view(row)
    await assign(db, row, body, user.id)
    row.revision += 1
    log(db, user.id, user.id, "obligation.updated", obligation_id=str(oid), before=before, snapshot=view(row))
    await db.commit()
    return view(row)

@router.delete("/{oid}")
async def remove(oid: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    row = await owned(db, oid, user.id)
    log(db, user.id, user.id, "obligation.deleted", obligation_id=str(oid), snapshot=view(row))
    await db.delete(row)
    await db.commit()
    return {"message": "Deleted"}

@router.get("/calendar")
async def calendar_view(start: date, end: date, user=Depends(require_user), db=Depends(get_db)):
    if end < start or (end-start).days > 366:
        raise HTTPException(400, "Choose a range of at most 367 days")
    rows = (await db.execute(select(Obligation).where(Obligation.owner_id == user.id))).scalars()
    return sorted([{**view(r), "occurrence": d.isoformat(), "status": "overdue" if d < now().date() else "upcoming"}
        for r in rows for d in occurrences(r, start, end)], key=lambda x: x["occurrence"])

@router.get("/history")
async def history(user=Depends(require_user), db=Depends(get_db)):
    rows = (await db.execute(select(AccessAudit).where(AccessAudit.owner_id == user.id,
        AccessAudit.action.like("obligation.%")).order_by(AccessAudit.created_at.desc()).limit(200))).scalars()
    return [{"action": r.action, "details": r.details, "created_at": r.created_at} for r in rows]

@router.get("/suggestions")
async def suggestions(user=Depends(require_user), db=Depends(get_db)):
    rows = (await db.execute(select(Document).where(Document.user_id == user.id,
        Document.status == "user_reviewed"))).scalars()
    result = []
    mapping = {"renewal_date": "insurance", "maturity_date": "maturity", "repayment_date": "loan", "due_date": "recurring"}
    for doc in rows:
        fields = {f["key"]: f["value"] for f in doc.extraction["reviewed"]["fields"]}
        for key, category in mapping.items():
            if fields.get(key):
                try:
                    date.fromisoformat(fields[key])
                except ValueError:
                    continue
                amount = fields.get({"insurance": "premium", "loan": "emi_amount", "recurring": "amount"}.get(category, ""))
                if key == "repayment_date" and fields.get("emi_amount"):
                    category = "emi"
                result.append({"document_id": str(doc.id), "name": doc.filename, "category": category,
                    "due": fields[key], "amount": amount, "currency": fields.get("currency"), "page_field": key})
    return result

"""Owner-only links between existing passport records, obligations and contacts."""
import hashlib
import uuid
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.db import get_db
from app.deps import require_user
from app.models import FinancialRecord
from app.continuity_models import Contact, Obligation
from app.dependency_models import DependencyLink
from app.services.security import audit

router = APIRouter(prefix="/dependencies", tags=["financial dependencies"])
Kind = Literal["record", "obligation", "contact"]
MODELS = {"record": (FinancialRecord, FinancialRecord.user_id),
          "obligation": (Obligation, Obligation.owner_id), "contact": (Contact, Contact.owner_id)}

class Node(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Kind
    id: uuid.UUID

class LinkInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source: Node
    target: Node
    label: str = Field(min_length=2, max_length=80)

    @model_validator(mode="after")
    def distinct(self):
        if self.source == self.target:
            raise ValueError("Choose two different items")
        return self

def node_ref(row, side):
    for kind in MODELS:
        value = getattr(row, f"{side}_{kind}_id")
        if value:
            return {"kind": kind, "id": str(value)}
    raise RuntimeError("Invalid dependency link")

def link_view(row):
    return {"id": str(row.id), "source": node_ref(row, "source"), "target": node_ref(row, "target"),
            "label": row.label, "updated_at": row.updated_at}

async def assign(db, row, body, owner):
    for side in ("source", "target"):
        ref = getattr(body, side)
        model, owner_col = MODELS[ref.kind]
        found = (await db.execute(select(model.id).where(model.id == ref.id, owner_col == owner))).scalar_one_or_none()
        if not found:
            raise HTTPException(404, "Dependency item unavailable")
        for kind in MODELS:
            setattr(row, f"{side}_{kind}_id", ref.id if ref.kind == kind else None)
    row.label = body.label
    raw = f"{body.source.kind}:{body.source.id}|{body.target.kind}:{body.target.id}|{body.label.lower()}"
    row.fingerprint = hashlib.sha256(raw.encode()).hexdigest()

async def save(db):
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Relationship already exists or an item was removed") from None

@router.get("")
async def listing(user=Depends(require_user), db=Depends(get_db)):
    nodes = []
    for kind, (model, owner_col) in MODELS.items():
        rows = (await db.execute(select(model).where(owner_col == user.id))).scalars()
        for row in rows:
            category = row.category if kind != "contact" else row.relationship
            nodes.append({"kind": kind, "id": str(row.id), "name": row.name, "category": category})
    links = (await db.execute(select(DependencyLink).where(DependencyLink.owner_id == user.id)
                              .order_by(DependencyLink.updated_at.desc()))).scalars()
    return {"nodes": nodes, "links": [link_view(row) for row in links]}

@router.post("", status_code=201)
async def create(body: LinkInput, user=Depends(require_user), db=Depends(get_db)):
    row = DependencyLink(owner_id=user.id)
    await assign(db, row, body, user.id)
    db.add(row)
    audit(db, user.id, "dependency.created")
    await save(db)
    return link_view(row)

async def owned(db, lid, owner):
    row = (await db.execute(select(DependencyLink).where(DependencyLink.id == lid,
        DependencyLink.owner_id == owner).with_for_update())).scalar_one_or_none()
    if not row:
        raise HTTPException(404, "Relationship unavailable")
    return row

@router.put("/{lid}")
async def update(lid: uuid.UUID, body: LinkInput, user=Depends(require_user), db=Depends(get_db)):
    row = await owned(db, lid, user.id)
    await assign(db, row, body, user.id)
    audit(db, user.id, "dependency.updated")
    await save(db)
    return link_view(row)

@router.delete("/{lid}")
async def remove(lid: uuid.UUID, user=Depends(require_user), db=Depends(get_db)):
    row = await owned(db, lid, user.id)
    await db.delete(row)
    audit(db, user.id, "dependency.deleted")
    await save(db)
    return {"message": "Relationship deleted"}

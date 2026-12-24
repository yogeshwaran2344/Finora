import uuid
from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base
from app.models import now


class DependencyLink(Base):
    __tablename__ = "dependency_links"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    source_record_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("financial_records.id", ondelete="CASCADE"))
    source_obligation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("obligations.id", ondelete="CASCADE"))
    source_contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trusted_contacts.id", ondelete="CASCADE"))
    target_record_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("financial_records.id", ondelete="CASCADE"))
    target_obligation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("obligations.id", ondelete="CASCADE"))
    target_contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trusted_contacts.id", ondelete="CASCADE"))
    label: Mapped[str] = mapped_column(String(80))
    fingerprint: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    __table_args__ = (
        CheckConstraint("num_nonnulls(source_record_id, source_obligation_id, source_contact_id) = 1", name="ck_dependency_source"),
        CheckConstraint("num_nonnulls(target_record_id, target_obligation_id, target_contact_id) = 1", name="ck_dependency_target"),
        UniqueConstraint("owner_id", "fingerprint"),
    )

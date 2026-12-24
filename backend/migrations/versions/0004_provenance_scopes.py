"""Bind record provenance and emergency approvals to reviewed versions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("financial_records", sa.Column("document_version_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_record_document_version", "financial_records", "document_versions",
                          ["document_version_id"], ["id"], ondelete="SET NULL")
    # Historical AI labels cannot be substantiated from the stored record payload.
    op.execute("UPDATE financial_records SET source = 'document_supported' WHERE source = 'ai_extracted'")
    if "scope_digest" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("emergency_requests")}:
        op.add_column("emergency_requests", sa.Column("scope_digest", sa.String(64), nullable=True))
    if "scope_record_ids" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("emergency_requests")}:
        op.add_column("emergency_requests", sa.Column("scope_record_ids", postgresql.JSONB(), nullable=True))
    # Existing approvals have no bound snapshot and must be requested again.
    op.execute("UPDATE emergency_requests SET status = 'revoked' WHERE status = 'approved'")
    op.execute("UPDATE legacy_grants SET active = false WHERE active = true")

def downgrade():
    op.drop_column("emergency_requests", "scope_record_ids")
    op.drop_column("emergency_requests", "scope_digest")
    op.drop_constraint("fk_record_document_version", "financial_records", type_="foreignkey")
    op.drop_column("financial_records", "document_version_id")

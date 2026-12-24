"""Initial FinPass schema."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    uid = postgresql.UUID(as_uuid=True)
    def user_id():
        return sa.Column("user_id", uid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    def pk():
        return sa.Column("id", uid, primary_key=True)
    def timestamp(name):
        return sa.Column(name, sa.DateTime(timezone=True), nullable=False)
    op.create_table("users", pk(),
        sa.Column("full_name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("phone", sa.String(16), nullable=False),
        sa.Column("password_hash", sa.Text, nullable=False),
        sa.Column("verified", sa.Boolean, nullable=False),
        sa.Column("mfa_secret", sa.Text), sa.Column("pending_mfa", sa.Text),
        sa.Column("last_totp_step", sa.Integer), timestamp("created_at"))
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_table("auth_tokens", pk(), user_id(),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("purpose", sa.String(24), nullable=False), timestamp("expires_at"),
        sa.Column("consumed", sa.Boolean, nullable=False))
    op.create_index("ix_auth_tokens_user_id", "auth_tokens", ["user_id"])
    op.create_index("ix_auth_tokens_digest", "auth_tokens", ["digest"], unique=True)
    op.create_table("login_sessions", pk(), user_id(),
        sa.Column("digest", sa.String(64), nullable=False), timestamp("expires_at"), timestamp("created_at"))
    op.create_index("ix_login_sessions_user_id", "login_sessions", ["user_id"])
    op.create_index("ix_login_sessions_digest", "login_sessions", ["digest"], unique=True)
    op.create_table("rate_buckets", sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("count", sa.Integer, nullable=False), timestamp("expires_at"))
    op.create_table("documents", pk(), user_id(),
        sa.Column("filename", sa.String(200), nullable=False), sa.Column("mime", sa.String(40), nullable=False),
        sa.Column("storage_key", sa.String(80), nullable=False, unique=True),
        sa.Column("category", sa.String(32), nullable=False), sa.Column("status", sa.String(32), nullable=False),
        sa.Column("extraction", postgresql.JSONB), timestamp("created_at"))
    op.create_index("ix_documents_user_id", "documents", ["user_id"])
    op.create_table("financial_records", pk(), user_id(),
        sa.Column("document_id", uid, sa.ForeignKey("documents.id", ondelete="SET NULL")),
        sa.Column("category", sa.String(32), nullable=False), sa.Column("name", sa.String(160), nullable=False),
        sa.Column("amount", sa.String(40)), sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("due_date", sa.String(10)), sa.Column("details", postgresql.JSONB, nullable=False),
        sa.Column("source", sa.String(24), nullable=False), sa.Column("fingerprint", sa.String(64), nullable=False),
        timestamp("updated_at"), sa.UniqueConstraint("user_id", "fingerprint"))
    op.create_index("ix_financial_records_user_id", "financial_records", ["user_id"])
    op.create_table("audit_logs", pk(), user_id(),
        sa.Column("event", sa.String(80), nullable=False), timestamp("created_at"))
    op.create_index("ix_audit_logs_user_id", "audit_logs", ["user_id"])

def downgrade():
    for table in ("audit_logs", "financial_records", "documents", "rate_buckets",
                  "login_sessions", "auth_tokens", "users"):
        op.drop_table(table)

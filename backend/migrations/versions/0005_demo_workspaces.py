"""Add isolated synthetic demo workspaces."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("users", sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()))
    uid = postgresql.UUID(as_uuid=True)
    op.create_table("demo_runs",
        sa.Column("id", uid, primary_key=True),
        *[sa.Column(name, uid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
          for name in ("owner_id", "contact_id", "second_contact_id")],
        sa.Column("encrypted_password", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_demo_runs_expires_at", "demo_runs", ["expires_at"])

def downgrade():
    op.drop_table("demo_runs")
    op.drop_column("users", "is_demo")

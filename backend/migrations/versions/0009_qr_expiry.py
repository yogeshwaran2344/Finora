"""Expire emergency QR request links after 90 days."""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    # Earlier migrations create some tables from current model metadata.
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("emergency_codes")}
    if "expires_at" not in columns:
        op.add_column("emergency_codes", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE emergency_codes SET expires_at = CURRENT_TIMESTAMP + INTERVAL '90 days' "
               "WHERE digest IS NOT NULL AND expires_at IS NULL")


def downgrade():
    op.drop_column("emergency_codes", "expires_at")

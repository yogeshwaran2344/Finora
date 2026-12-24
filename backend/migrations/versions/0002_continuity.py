"""Add obligations, trusted contacts and emergency access."""
from alembic import op
from app.db import Base
from app import continuity_models

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None
TABLES = ("trusted_contacts", "emergency_codes", "emergency_requests", "continuity_audit",
          "continuity_notices", "obligations", "reminder_deliveries")

def upgrade():
    Base.metadata.create_all(op.get_bind(), tables=[Base.metadata.tables[n] for n in TABLES])

def downgrade():
    Base.metadata.drop_all(op.get_bind(), tables=[Base.metadata.tables[n] for n in TABLES])

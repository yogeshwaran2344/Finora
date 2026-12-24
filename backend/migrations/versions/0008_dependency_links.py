"""Add owner-scoped financial dependency links."""
from alembic import op
from app.db import Base
from app import continuity_models, dependency_models

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

def upgrade():
    Base.metadata.tables["dependency_links"].create(op.get_bind())

def downgrade():
    op.drop_table("dependency_links")

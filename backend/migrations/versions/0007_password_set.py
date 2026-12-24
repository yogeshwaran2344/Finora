"""Track whether a Google-created account has a user-set password."""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("users", sa.Column("password_set", sa.Boolean(), nullable=False, server_default=sa.true()))
    # Existing linked accounts may have either a real password or a generated one.
    # Ask them to establish a password without disabling their existing credentials.
    op.execute("UPDATE users SET password_set = false WHERE google_subject IS NOT NULL")

def downgrade():
    op.drop_column("users", "password_set")

from alembic import op
from app.db import Base
from app import legacy_models

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None
TABLES = ("document_versions", "security_events", "legacy_grants", "legacy_cases", "legacy_tasks", "institution_contacts")

def upgrade():
    Base.metadata.create_all(op.get_bind(), tables=[Base.metadata.tables[n] for n in TABLES])
    op.execute("""CREATE FUNCTION finpass_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN RAISE EXCEPTION 'Audit events are append only'; END; $$""")
    op.execute("""CREATE TRIGGER security_events_immutable BEFORE UPDATE OR DELETE ON security_events
      FOR EACH ROW EXECUTE FUNCTION finpass_append_only()""")

def downgrade():
    op.execute("DROP TRIGGER security_events_immutable ON security_events")
    op.execute("DROP FUNCTION finpass_append_only()")
    Base.metadata.drop_all(op.get_bind(), tables=[Base.metadata.tables[n] for n in TABLES])

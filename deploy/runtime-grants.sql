-- Run as the database owner after each migration.
DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT tablename FROM pg_tables
           WHERE schemaname = 'public' AND tablename NOT IN ('security_events', 'continuity_audit', 'alembic_version')
  LOOP
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.%I TO finpass_app', r.tablename);
  END LOOP;
END $$;
GRANT SELECT, INSERT ON TABLE public.security_events TO finpass_app;
GRANT SELECT, INSERT ON TABLE public.continuity_audit TO finpass_app;
REVOKE UPDATE, DELETE, TRUNCATE ON TABLE public.security_events, public.continuity_audit FROM finpass_app;
REVOKE ALL ON TABLE public.security_events FROM PUBLIC;
REVOKE ALL ON TABLE public.continuity_audit FROM PUBLIC;

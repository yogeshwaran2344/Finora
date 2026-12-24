# Deploy FINORA on Render

The root `render.yaml` defines a Docker web service, a private PostgreSQL database and a persistent vault disk. The web service serves the built React app and API from one HTTPS origin. A reminder task runs in the web process. This configuration uses paid resources for persistent storage and database durability. Review the estimated costs in Render before creating them.

## Create the deployment

1. Open [Deploy to Render](https://render.com/deploy?repo=https%3A%2F%2Fgithub.com%2Fyogeshwaran2344%2FFinora). Sign in and authorize access to the GitHub repository if prompted.
2. Review the Blueprint and select a region. Keep the web service and database in the same region.
3. Enter `SMTP_FROM` (for example `FINORA <your-gmail-address>`), `SMTP_USERNAME` (the Gmail address), and `SMTP_PASSWORD` (its Google app password) in Render's secret fields. Do not commit these values. The service uses Gmail STARTTLS on port 587. Verify delivery after deployment.
4. Create the Blueprint and wait for the build and migrations. Open the web service's HTTPS URL and check `/api/v1/health`.
5. Register with an inbox you control and verify the email OTP, then test login and document access. Test the isolated demo separately. Google sign-in requires `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in Render and the exact HTTPS callback `/api/v1/auth/google/callback` registered in Google Cloud. It remains unavailable until configured.

Render sets `RENDER_EXTERNAL_URL` for the web service. FINORA uses it for the public origin and callback by default. For a custom domain, explicitly set `APP_PUBLIC_URL`, `FRONTEND_ORIGINS`, and `GOOGLE_REDIRECT_URI` to the HTTPS domain and update the Google OAuth configuration. Optional LLM extraction requires separate `OPENAI_API_KEY` and `OPENAI_MODEL` settings and user consent. Without them, the LLM integration is unavailable.

## Operations and limitations

Render's private Postgres endpoint uses a self-signed certificate. The `render-internal` mode requires TLS on the private Render hostname but cannot verify the certificate identity. Other deployments should use a trusted CA via `DATABASE_TLS_CA`. Restrict public database access, as configured by the empty inbound allowlist. Render manages HTTPS at its edge.

The persistent disk is mounted at `/data`; document contents are encrypted by the application. Keep a protected backup of `ENCRYPTION_KEY` and verify the platform's disk and database backup and restore procedures. Database metadata is not application-encrypted. Do not use real financial documents until independent security and recovery reviews are complete.

Startup runs Alembic migrations against the configured database. Back up before upgrades. The Render-managed database credential currently owns the schema; a separate restricted runtime role and migration credential are recommended before production use. The single attached disk limits horizontal scaling. Monitor service logs, email delivery, reminder processing, disk space and database health. This deployment has no live bank integrations.

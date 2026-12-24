# Deploy FINORA on Render for zero hosting charges

The Blueprint uses a free Render web service, with PostgreSQL and a private S3-compatible bucket on Supabase Free and transactional email through Brevo Free. The app encrypts files before sending them to the bucket.

1. Create a Supabase Free project. In Connect, copy the **Session pooler** connection string on port 5432. Replace the password placeholder with the URL-encoded database password. Use this as `DATABASE_URL`. Omit libpq query parameters such as `sslmode`; the Blueprint enables certificate verification separately.
2. Create a **private** Supabase Storage bucket. Under Storage S3 settings, enable the protocol and generate server-side S3 access keys. Copy the S3 endpoint, region, bucket name, access key ID and secret into the five `VAULT_S3_*` Blueprint fields.
3. Configure a verified sender in Brevo and create an API key with transactional email access. Set `BREVO_API_KEY` and set `SMTP_FROM` to that verified sender address.
4. Create the Blueprint on the free web plan. Authorize GitHub access if prompted. Enter all secret values directly in Render. Keep a protected backup of Render's generated `ENCRYPTION_KEY`.
5. Once the app is live, check `/api/v1/health`, register with an inbox you control, submit the OTP, and upload and download a synthetic document. Confirm the document remains available after a restart.

Free providers impose limits on capacity, email and availability. Render can sleep between requests. Reminder notifications are generated when the relevant authenticated pages are accessed. Google sign-in and external LLM extraction retain their existing optional settings.

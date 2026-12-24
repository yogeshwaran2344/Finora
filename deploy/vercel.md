# Deploy FINORA on Vercel

Import the GitHub repository as two Vercel projects. Set the backend root to `backend` and use the FastAPI preset. Set the frontend root to `frontend` and use the Vite preset. The backend entry point is `backend/main.py`.

Serve the API under the frontend origin for cookie authentication. In the frontend project's Vercel configuration, insert a rewrite before the SPA fallback with source `/api/v1/:path*` and destination `https://YOUR-BACKEND.vercel.app/api/v1/:path*`. Set the frontend build variable `VITE_API_URL=/api/v1`.

Set `ENVIRONMENT=production`, `COOKIE_SECURE=true`, `APP_PUBLIC_URL` and `FRONTEND_ORIGINS` on the backend project. Use the frontend project's public HTTPS URL for both origin variables. Set `DATABASE_URL` to the Supabase session pooler URI and `DATABASE_TLS_CA=supabase-ca.crt` to use the included Supabase root CA. Configure `ENCRYPTION_KEY`, `SMTP_FROM`, `BREVO_API_KEY` and the five `VAULT_S3_*` settings. Keep the connection string and keys in Vercel environment settings.

From the backend directory run `python -m alembic upgrade head` with the hosted database settings in your local environment. A fresh deployment needs this migration before the API can serve accounts or documents. Verify `/api/v1/health` through the frontend URL and test OTP sign-in and a small synthetic upload.

Vercel Functions limit request and response bodies to 4.5 MB, so keep uploads below that limit, including multipart overhead. The existing scanned-document OCR requires the native Tesseract executable and is not provisioned by this entry point. On-demand reminders remain available independently of the long-running reminder worker.

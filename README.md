# FINORA

FINORA is a financial emergency and continuity workspace. It includes a React and TypeScript interface, a FastAPI service, PostgreSQL persistence, private document storage, and an optional consent-based extraction pipeline.

## Project structure

| Path | Purpose |
| --- | --- |
| `frontend/src/components` | Shared branding, navigation, and workspace layout |
| `frontend/src/pages` | Landing, authentication, dashboard, passport, vault, settings, and continuity screens |
| `frontend/src/lib` | API client, session state, and financial types |
| `frontend/src/data` | Clearly labeled, static dashboard preview data |
| `frontend/src/styles.css` | Tailwind CSS and shared responsive styles |
| `backend/app/routes` | Authentication, documents, records, obligations, contacts, emergency access, and legacy cases |
| `backend/app/services` | Security utilities and document intelligence processing |
| `backend/app` | Database models, configuration, dependencies, and API setup |
| `backend/migrations` | Alembic schema migrations |
| `backend/scripts` | Development-only account creation |
| `backend/tests` | PostgreSQL integration tests using synthetic documents |
| `compose.yaml` | Local PostgreSQL and Mailpit services |
| `deploy` | Production Compose, TLS gateway, database privileges, and encrypted backup tooling |

See the [quality review](docs/quality-review.md) and [deployment guide](deploy/README.md) for test coverage, limitations, and deployment instructions.

For a hosted deployment, see the [Render deployment guide](deploy/render.md) and root `render.yaml`.

The [final QA report](docs/final-qa-report.md) records the initial test results. The [stabilization report](docs/final-stabilization-report.md) records subsequent fixes, results and remaining checks. The dependency map connects existing records, obligations and contacts through owner-managed relationships.

The latest [product and security review](docs/product-security-review.md) covers provenance, scoped authorization, migration impact and deployment readiness. Revision `0004` revokes existing approvals and grants that lack scope bindings. Back up before migrating and reauthorize access afterward.

## Prerequisites

Install Node.js with npm, Python 3.11 or newer, PostgreSQL or Docker Compose, and Tesseract OCR for scanned documents. Ensure Tesseract is on PATH or set `TESSERACT_CMD` to its executable. Text PDFs do not require OCR.

## Local setup

Run these commands from the repository root in PowerShell.

```powershell
Copy-Item .env.example .env
Copy-Item backend/.env.example backend/.env
Copy-Item frontend/.env.example frontend/.env
py -3.12 -m venv backend/.venv
./backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
./backend/.venv/Scripts/python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
cd frontend
npm install
cd ..
```

Edit the two `.env` files before starting services. Set a unique `POSTGRES_PASSWORD` in the root file. Set the same URL-encoded password in `DATABASE_URL` in `backend/.env`, and paste the generated key into `ENCRYPTION_KEY`. Keep the key private and back it up securely. Never commit these files. If Python is available as `python`, use that in place of `py -3.12`.

Start PostgreSQL and the local email inbox.

```powershell
docker compose up -d
cd backend
./.venv/Scripts/python.exe -m alembic upgrade head
./.venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000
```

In a second terminal, start the frontend.

```powershell
cd frontend
npm run dev
```

Open [the dashboard preview](http://localhost:5173/demo), [the landing page](http://localhost:5173/welcome), or [the API documentation](http://localhost:8000/docs). Register at [the registration page](http://localhost:5173/register). Open [Mailpit](http://localhost:8025) to retrieve verification and password-reset links. The authenticated dashboard is at `/dashboard`. The preview contains synthetic data only.

Mailpit captures messages locally. It does not deliver to Gmail or other external inboxes.
If using the included Windows local launcher without Docker, it enables a loopback-only
development inbox at [127.0.0.1:8025](http://127.0.0.1:8025/). Request a new verification
link after starting the API. Captured messages contain sensitive one-time links in
`.local-run/mailbox`; keep that directory private.

Registration and password or Google sign-in now require a six-digit email code.
Codes expire after 10 minutes and can be used once. After successful registration
verification, FINORA creates the session and opens the dashboard. Enrolled
authenticator MFA remains an additional step during sign-in. Request a new code
from the verification screen if necessary. Password resets still use expiring links.

For actual email delivery, leave `DEV_MAILBOX_DIR` unset and configure
`SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_USERNAME`, `SMTP_PASSWORD` and
`SMTP_STARTTLS=true` using your mail provider's SMTP settings. Use an authorized
sender address and restart the API. Never commit SMTP credentials. Delivery failures
are logged by exception type only, without addresses or tokens. Public responses remain
generic to prevent account enumeration.

### Gmail SMTP for the Windows local launcher

Enable 2-Step Verification on the sender Google account and create an
[app password](https://support.google.com/accounts/answer/185833). Some managed
accounts cannot create app passwords. From the project root, run

```powershell
./.local-run/venv/Scripts/python.exe backend/scripts/configure_gmail.py
```

Enter the sender address and app password in the terminal prompts. The password
is hidden, SMTP authentication is checked, and the local API is restarted when
available. Request a new OTP after setup. Never paste the app password into chat.
The launcher loads private `backend/.env.local` after `backend/.env`. Gmail uses
`smtp.gmail.com` with STARTTLS on port 587.
For a browser setup form, run

```powershell
./.local-run/venv/Scripts/python.exe backend/scripts/local_email_setup.py
```

Then open [local email setup](http://127.0.0.1:8765/). The form is available only
on the local computer and shuts down after successful setup.
For other providers, configure SMTP in `backend/.env` and restart the API.
The local launcher uses the development inbox until SMTP credentials are configured.

## Optional Google sign-in

In [Google Cloud Console](https://console.cloud.google.com/), configure the OAuth consent
screen with an External audience for personal and external Workspace accounts. While
testing, add test users. For public access, publish the app to production and complete
any verification Google requests. Workspace administrators can still restrict access.
Use only the `openid`, `email`, and `profile` scopes for this integration.

Create an OAuth client of type Web application. Register the exact redirect URI
`http://localhost:8000/api/v1/auth/google/callback` for local development. Set these
values privately in `backend/.env` or your secret manager.

```dotenv
GOOGLE_CLIENT_ID=YOUR_WEB_CLIENT_ID
GOOGLE_CLIENT_SECRET=YOUR_WEB_CLIENT_SECRET
GOOGLE_REDIRECT_URI=http://localhost:8000/api/v1/auth/google/callback
```

Restart the API and apply migrations with `alembic upgrade head`. Google-created accounts can request a password setup link in Settings for password-protected actions. Open
`http://localhost:5173/login` using the same hostname. For production, use a separate
OAuth client, register `https://YOUR_DOMAIN/api/v1/auth/google/callback`, and set
`APP_PUBLIC_URL` to `https://YOUR_DOMAIN`. Keep the client secret private.

Existing password accounts link Google from Settings after password reauthentication.
New Google accounts can set a password using the password-reset email flow, and should
complete their phone number in Settings. Configure SMTP for that flow. FINORA still
requires an enrolled authenticator code after Google sign-in. Google sign-in remains
disabled until credentials are configured.

“Remember me” creates a session lasting up to 30 days. Without it, the cookie is a
browser-session cookie and the server session expires after 12 hours. Logout revokes
the current session.

To create an optional local verified demo account, run the following from `backend`. The script refuses to run outside development and prompts for a password.

```powershell
./.venv/Scripts/python.exe -m scripts.create_demo
```

## Document intelligence

Uploads are limited to 10 MB and 30 PDF pages. PDF text is extracted with PyMuPDF and scanned pages or images use Tesseract. Original files are encrypted in the private storage directory and served only through authenticated, owner-checked download endpoints.

For external AI extraction, configure `OPENAI_API_KEY` and `OPENAI_MODEL` in `backend/.env`. The model must support JSON responses. Only check the consent box when you intend to send extracted document text to OpenAI. Without consent or configuration, no document text is sent to an external provider. Extraction results are schema-validated and require review. Users then explicitly save a linked passport record. Confidence is a model estimate and does not establish institution verification.

## Data and security

Sessions use random, database-backed tokens in HttpOnly, SameSite=Strict cookies. Mutating requests require an allowed Origin. Login and sensitive authentication endpoints use shared PostgreSQL rate counters. Passwords use Argon2, reset and verification tokens are hashed and expire, and TOTP secrets are encrypted. Record and document queries are scoped to the authenticated user.

Dashboard figures use active user-declared records. Different currencies are shown separately and never added together. Insurance coverage is excluded from asset totals. An uploaded statement is not a live bank connection or institution verification.

For production, set `ENVIRONMENT=production`, `COOKIE_SECURE=true`, HTTPS frontend origins and a same-site API deployment. Configure real SMTP with TLS, managed secrets, encrypted database disks and backups, private storage permissions, request-body limits at the reverse proxy, monitoring, and retention policies. Keep the encryption key stable. The local Mailpit and HTTP settings are development-only. Configure trusted proxy handling before relying on client IP rate limits.

## Verification

```powershell
cd frontend
npm run build
cd ../backend
# Create a disposable database ending in _test first.
docker compose -f ../compose.yaml --env-file ../.env exec postgres createdb -U finpass finpass_test
$env:TEST_DATABASE_URL = "postgresql+asyncpg://finpass:YOUR_URL_ENCODED_PASSWORD@localhost:5432/finpass_test"
./.venv/Scripts/python.exe -m pytest -q
```

Integration tests require an explicitly named test database and create synthetic accounts and a synthetic PDF. Email delivery and the external AI response are stubbed in the test process. Tests cover registration, verification, login, MFA, logout, password reset, protected endpoints, ownership, record CRUD, dashboard updates, private document downloads, and extraction review. Real provider calls and Tesseract OCR require separate configuration and testing.

An optional browser smoke test is available in `frontend/tests/smoke.mjs`. Start the local app and an isolated Chromium or Edge profile with a loopback remote-debugging port. Use Node 22 or newer. Set `BROWSER_DEBUG_URL` if the port differs from 9222 and `FINPASS_UI_URL` if the app differs from localhost:5173. Supply `FINPASS_TEST_EMAIL` and `FINPASS_TEST_PASSWORD` through your environment for a synthetic verified account, then run `node tests/smoke.mjs` from `frontend`. Remove the environment variables and close the isolated browser afterward.

## Remaining work

The legacy assistant supports scoped, manually reviewed continuity cases and task tracking. There is no institution integration or live balance feed. Production deployment still needs operational review, a durable background job queue for extraction, key rotation and recovery procedures, email deliverability monitoring, account recovery for lost MFA devices, and a security assessment. AI provider accuracy and OCR quality depend on the source document and configuration.

## Obligation monitor and continuity demo

After applying migrations, run the following from `backend` in development.

```powershell
./.venv/Scripts/python.exe -m scripts.seed_continuity_demo
./.venv/Scripts/python.exe -m scripts.reminder_worker
```

The seed script prompts for passwords and creates two verified synthetic accounts, `owner@finpass.example` and `contact@finpass.example`, plus a private synthetic PDF, declared records and a monthly EMI. It refuses to run outside development or overwrite existing accounts. The worker creates in-app reminders each minute. Opening the obligation or notification screen also checks due reminders. Dates use UTC, and reminders expire after their due day. No payment is marked paid.

1. Sign in as the owner and invite the contact from Trusted contacts. Retrieve the invitation link from Mailpit.
2. Open the link in a separate browser profile, sign in as the contact, and accept it.
3. As the owner, set permissions, select the synthetic EMI under Selected obligations, and generate the emergency QR.
4. Copy the request link or scan the QR as the contact, choose Obligations, submit simulated evidence, and request access.
5. As the owner, approve the request with password and a fresh MFA code if enabled. The contact can then view the selected obligation until expiry or revocation.
6. Change permissions or revoke the QR to invalidate existing access. Review the audit history and notifications in Emergency access.

The QR contains a random request URL only. The simulator records a self-reported scenario and owner approval. It does not establish legal incapacity or independently verify a hospital record. Email verification and authenticated contact membership establish the prototype identity binding. Permission changes invalidate existing grants. Shared document viewing is restricted to selected documents and rechecked server-side. A recipient can still save information they are allowed to view.

The monitor suggests deadlines from user-reviewed document extractions. Users must review and save each suggestion. The authorization engine uses deterministic rules and owner approval, with no AI approval or payment initiation. Notifications are in-app.

The PostgreSQL integration suite also exercises two synthetic accounts, reminder creation and editing, expired reminders, ownership isolation, approval, expiry, and permission/QR revocation.

## Long-term continuity demonstration

Use the two synthetic accounts from the development seed described above. After accepting the contact invitation, open Legacy assistant as the owner. Select individual records, documents and obligations, choose an expiry and designate the contact as requester. The account holder can serve as the simulated reviewer in this two-account demonstration. A separate verified contact can be designated for review when available.

As the requester, upload synthetic evidence to the vault and initiate a case. As the reviewer, inspect the evidence and record the manual decision. The requester can then open the permitted summary, download authorized document versions, generate guidance and track tasks. Revoke the authorization to stop further disclosure. This workflow records a reported event and a simulated review. It does not establish death, legal incapacity or authority to transfer assets.

Document versions retain hashes and encrypted originals. Long-term grants pin document versions. Institution contact details are entered by the owner and labeled unverified. External guidance sends category counts only after consent. Without consent, the assistant returns clearly labeled template guidance.

# FINORA integration and quality review

## Completed functionality

Registration, email verification, password reset, Argon2 password hashing, cookie sessions, logout, TOTP MFA and profile updates are connected to PostgreSQL. The financial passport supports record creation, editing and deletion. Dashboard totals use declared data and keep currencies separate.

The private vault validates PDF and image uploads, encrypts stored files with Fernet, records SHA-256 hashes and retains document versions. Extraction supports PyMuPDF, Tesseract and consent-based LLM processing. Users review extracted fields before creating linked records.

The obligation monitor supports manual records, document-derived suggestions, calendar views and in-app reminders. Trusted contacts accept invitations using verified accounts. Emergency QR requests, owner decisions, expiry and revocation use server-side checks. No bank payments are initiated.

Long-term continuity uses separate scoped grants, reported-event cases, evidence review, authorization expiry, task tracking and guidance. Selected documents are pinned to versions. Institution contacts are user-entered and unverified. Guidance is labeled as template or AI-generated. The prototype never establishes death, legal incapacity or ownership.

## Verification performed

Four PostgreSQL integration tests passed using synthetic users and PDFs. They cover registration, login, MFA, password reset, logout, expired sessions, protected endpoints, record CRUD and dashboard totals, upload validation, private downloads, integrity failures, extraction review, reminders, contact isolation, QR access, expiry, revocation, continuity review, scoped disclosure, version pinning, tasks, audit immutability and development seeding.

The external extraction provider and email delivery were stubbed in the integration tests. PostgreSQL migration and runtime-role privilege SQL were exercised locally. The role cannot update or delete security events.

The frontend TypeScript and Vite production build passed. Headless Edge smoke checks exercised public pages, login through the form and all workspace routes at desktop and 390-pixel mobile widths. The checks found no runtime exceptions or horizontal page overflow at the tested mobile size. This is not a comprehensive accessibility or visual review.

## Incomplete functionality

Live LLM calls, SMTP delivery, Tesseract OCR on scans, public TLS, Docker Compose deployment and encrypted backup restoration require environment-specific testing. The application has no institution verification, legal adjudication, live balance feed or payment integration. Institution verified is reserved for a future authorized integration.

Background extraction runs in the API process. A durable queue, retries and operational monitoring remain to be added. MFA recovery and encryption-key rotation need dedicated procedures.

## Known limitations and bugs

An interrupted extraction can leave a document in a processing state. File-signature and parser validation do not replace malware scanning. A recipient can retain information they were permitted to view. The interface periodically clears an expired or revoked continuity disclosure, while the server checks authorization on each request.

The two-account demonstration uses the owner as simulated reviewer. An independently designated reviewer requires a third verified account. Browser smoke tests used an empty workspace and did not cover every interactive state or assistive technology.

## Security issues and deployment risks

The application encrypts vault files and MFA secrets. Other financial metadata requires encrypted database volumes and backups. Production TLS, certificate ownership, trusted-proxy settings, secrets management and backup recovery depend on operator configuration.

Audit events are append-only to the runtime role and protected by a database trigger. A database owner or host administrator can still alter the database. Establish independent audit retention and monitoring before production use. No security or regulatory certification is claimed.

## Deployment instructions

Follow the [deployment guide](../deploy/README.md) for certificates, environment variables, migration privileges, startup and recovery. Local setup and synthetic account creation are documented in the [root README](../README.md).

## Recommended improvements

Prioritize an independent security assessment, malware scanning, durable jobs, secure key rotation, MFA recovery, verified backup restoration and centralized alerting. Add broader browser automation, accessibility testing and real-provider tests in an isolated environment. Obtain qualified legal and institutional review before introducing real continuity decisions.

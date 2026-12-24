# FinPass / FINORA stabilization report

## Outcome

The API, database and browser smoke suite passed using synthetic data. The production build and frontend unit tests pass. The application is suitable for a controlled demonstration. This is not a production-security sign-off.

## Issues fixed

- Emergency QR links now expire after 90 days. Expiry is checked when displaying a QR, requesting access, approving a request and disclosing data. Regeneration and revocation invalidate earlier grants. Migration `0009` gives existing active codes a 90-day window from migration.
- QR and contact locks now follow a consistent order during authorization, reducing the risk of a database deadlock.
- Sensitive reauthentication serializes authenticator-code consumption. Password login, Google session issuance and MFA changes lock the user before issuing or changing sessions. Enabling or disabling MFA revokes other sessions and pending MFA challenges.
- Token consumption locks the user before the token to avoid conflicting with password resets and MFA changes. Document extraction retries lock the document before queuing work.
- Deployment grants now restrict both security events and continuity audit history to select and insert for the runtime role. Database owners retain administrative powers.
- The emergency page shows QR expiry and retains the displayed QR if revocation fails. The approved login design remains unchanged.

## Verification

| Check | Result |
| --- | --- |
| Backend, API and two-account authorization | 22 passed, 0 skipped. Covers registration, sessions, concurrent MFA use, uploads, record validation and duplication, scoped emergency disclosure, QR expiry/revocation, permissions, continuity review and audit history. |
| PostgreSQL | Fresh migration to `0009`, upgrade from `0008` with an existing QR, and restricted runtime audit privileges passed. |
| Document processing | Synthetic PDF/image tests, mocked OCR fallback, real Tesseract English OCR and QR decoding passed. The QR test also decoded a generated emergency QR. Provider response validation uses a stub. |
| SMTP | Local STARTTLS exchange with a verified test certificate passed. Public mail delivery remains unverified. |
| Frontend | Three Node unit tests and the TypeScript/Vite production build passed. |
| Browser smoke | Passed in the desktop execution environment. Checked public routes, protected redirect and login, desktop/mobile workspace navigation, passport CRUD, dashboard updates, dependency-map interactions and stored HTML rendering. |

The previous audit's unavailable PostgreSQL helper and loan-provenance regression were resolved in the earlier review and the related tests pass again. During this pass a new test initially left an async database pool attached to a closed pytest event loop. The test now disposes the pool and the suite passes. A competing QA run also stopped the shared test cluster, so the local runner was changed to avoid stopping a cluster it failed to start. The final desktop-environment rerun passed after installing the QR decoder and supplying the English OCR model.

## Remaining manual verification and risks

- Confirm actual browser interactions on the presentation device, including login, QR display/revocation and mobile layout. The automated API tests exercise authorization independently of the browser.
- Benchmark live OCR and LLM output against labelled synthetic documents. The real OCR test uses one synthetic English image. Provider responses are still simulated in tests, and model confidence is uncalibrated.
- Verify Google OAuth with the deployed client and callback, SMTP delivery to a real test inbox, public TLS and database certificate validation in the intended environment. Google token exchange was stubbed in the API tests.
- Rehearse the documented encrypted backup and full restore with Docker, `age` and PostgreSQL client tools. These deployment tools and a production environment were unavailable here.
- Independent penetration testing, malware scanning, load and concurrent-revocation testing, durable document jobs, key rotation and monitoring remain outstanding. Audit retention also needs an operational policy. No legal or institutional verification is implied.

## Deployment and reproduction

Back up the database and vault. Run `python -m alembic upgrade head` from `backend` with the migration-owner connection, then reapply `deploy/runtime-grants.sql`. Follow the [deployment guide](../deploy/README.md) for TLS, secrets and recovery.

Run `python -m pytest -q -ra` from `backend` with `TEST_DATABASE_URL` pointing to a disposable PostgreSQL database ending in `_test`. Run `npm test` and `npm run build` from `frontend`. The browser smoke script in `frontend/tests/smoke.mjs` requires an isolated Chromium debugging endpoint and synthetic test credentials. Never run its mutating checks on real accounts.

## OCR and browser QA setup

Install the optional test decoder with `python -m pip install -r backend/requirements-qa.txt` in the backend virtual environment. The OCR test requires `tesseract` on PATH and a valid English `eng.traineddata`. Set `TESSDATA_PREFIX` to the directory containing that file if needed. The local QA run used Tesseract 5.5.3 and the official `tessdata_fast` English model, with its Git blob hash verified. The Windows installer registered a Tesseract uninstall entry. The runtime and model are under the ignored `.local-run/tools` directory.

For browser testing, use a separate Edge profile and loopback debugging port. See the browser smoke instructions in the root README. Run the test in a normal desktop session if the sandboxed headless renderer stalls. Keep the debugging port private and close that Edge profile afterward.

# FINORA final QA review

## Scope and results

The review used an isolated PostgreSQL cluster, synthetic accounts and documents, and a separate headless Edge profile. No existing user database was used. The backend suite exercises real database persistence and API authorization. Email, Google token exchange and LLM responses are stubbed where noted below.

| Check | Status | Result |
| --- | --- | --- |
| PostgreSQL migrations | PASS | Fresh database upgraded through revision `0008`. |
| Backend pytest | PASS | 16 cases passed. Includes six synthetic PDF extraction/schema cases. |
| Frontend production build | PASS | TypeScript and Vite build completed. |
| Browser navigation | PASS | Public pages and eight workspace pages at 1440px and 390px, with no horizontal overflow or uncaught runtime exceptions in the smoke run. |
| Browser workflows | PASS | Passport create/edit/delete, dashboard updates, dependency relationship create/edit/delete. |
| Stored HTML handling | PASS | Browser rendered a synthetic HTML payload as text. Backend tests also stored SQL-like text as data and verified the account remained accessible. |
| Live OCR | NOT TESTED | Tesseract was unavailable on the test host. PNG upload validation was exercised. |
| Live LLM accuracy | NOT TESTED | Provider responses were stubbed. Schema and literal page matches were tested. |
| Live Google, SMTP and TLS | NEEDS MANUAL VERIFICATION | OAuth verification and exchange were tested with synthetic tokens and a stub exchange. Mail delivery and deployed certificates need environment testing. |
| Physical QR scanning | NOT TESTED | QR PNG generation and the underlying request link were tested. The optional QR decoder was unavailable. |
| Backup restoration and production deployment | NOT TESTED | Compose, runtime privileges, encrypted volumes and TLS need an isolated deployment rehearsal. |

Counts describe the automated cases and browser checks above. They do not represent a comprehensive penetration test or accessibility audit.

The final run passed 16 backend test cases, one fresh migration run and one browser smoke suite. The frontend production build also passed. There were zero failures in these final runs. Earlier failures and their resolutions are listed below. Untested areas are marked in the results table.

## Functional coverage

| Area | Status | Evidence and limits |
| --- | --- | --- |
| Authentication | PASS | Registration, verification, login, logout, expired sessions, reset token reuse, MFA and protected API routes. Google signature/audience/issuer, state, linking and MFA were tested with synthetic identities. |
| Vault and extraction | PASS | PDF and PNG upload, invalid and oversized uploads, private downloads, versions, hash checks, review and missing-field handling. Live OCR and model quality remain unverified. |
| Passport and dashboard | PASS | Record CRUD, duplicate rejection, separate currencies, incomplete balances and source binding. Browser workflow checked dashboard updates. |
| Dependency map | PASS | Owner-scoped record, obligation and contact nodes; relationship CRUD, duplicate prevention, foreign-owner rejection and deletion cascade. |
| Obligations | PASS | Calendar occurrences, reminders, history, editing and expiry behavior. Payment is never inferred. |
| Contacts and permissions | PASS | Invitation acceptance, category scope, owner decisions, expiry, revocation and changed-data invalidation. Email transport was stubbed. |
| Emergency access | PASS | Invalid or disallowed requests denied, pending requests cannot disclose, approved disclosure is scoped, and expired or revoked access is denied. A QR scan alone does not authorize access. |
| Long-term continuity | PASS | Separate grant, evidence, manual review, scoped summary, tasks, guidance and revocation. Guidance is a template or unverified model output. |
| Audit | PASS | Sensitive workflow events, token/password exclusion checks and append-only security-event trigger. Database owners can still alter database objects. |
| Interactive demo | PASS | Isolated synthetic workspace, identity switches, restricted disclosure, expiry, continuity review and reset tested through the API. |

## Fixes and UI review

- Added the missing owner-only dependency map with stored relationships and server-side ownership checks.
- Verified document integrity before extraction, including before any provider call.
- Added password setup guidance for Google-created accounts using the existing email reset workflow.
- Preserved loan payment, insurance premium and maturity fields in document-to-passport drafts. Loan provenance requires a matching source and recognized loan type.
- Added dashboard retry/loading feedback, vault loading feedback and clearer continuity empty states.
- Improved mobile heading layout and calendar readability with a monthly agenda on narrow screens. Aligned dashboard metrics and panel headings.
- Reviewed desktop and mobile workspace screenshots. Full keyboard, screen-reader and device testing remains outstanding.

## Failures encountered

- The original local test helper could not reach its PostgreSQL instance. A separate loopback-only test cluster was used successfully.
- A new loan-provenance regression test initially failed because the loan mapping was checked before it was registered. The mapping was corrected and the test passed.
- Edge automation intermittently timed out at its first navigation. The harness now opens the initial URL directly, uses isolated ports and closes the browser after testing. Subsequent browser checks passed.

## Remaining risks and next actions

1. Before handling real data, arrange independent security testing, malware scanning and isolated document processing. Verify least-privilege PostgreSQL roles, private volumes, TLS and encrypted backup restoration.
2. Configure and verify SMTP and Google OAuth with the intended audience and exact callback URL. Existing linked Google accounts are marked as needing password setup after migration `0007` because their prior password origin cannot be determined reliably.
3. Benchmark live OCR and extraction on a labeled synthetic corpus. Model confidence is uncalibrated, and literal page matching cannot prove field correctness.
4. Add durable processing jobs, monitoring, MFA recovery and key rotation procedures. Test concurrent revocation and load.
5. Obtain qualified legal and institutional review before real continuity decisions. FINORA cannot establish legal ownership, operate accounts or transfer funds.

## Deployment and reproduction

Back up the database and vault, then run `alembic upgrade head` from `backend` with the migration-owner connection. Reapply `deploy/runtime-grants.sql` to the runtime role after migrations. Follow the [deployment guide](../deploy/README.md) for TLS, secrets and recovery.

Run backend tests against a disposable PostgreSQL database whose name ends in `_test`, with `TEST_DATABASE_URL` set. From `backend`, run `python -m pytest -q -ra`. Run `npm run build` from `frontend`. The browser smoke script in `frontend/tests/smoke.mjs` requires an isolated browser debugging endpoint and a synthetic test account. Setting `FINPASS_TEST_API_URL` enables its mutating dependency-map check. Never point these tests at real accounts.

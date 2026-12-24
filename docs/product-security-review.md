# FINORA product and security review

## Decision

FINORA is useful as a user-maintained financial inventory and controlled disclosure workspace. It does not establish account balances, legal authority or institution verification. The current build is suitable for an isolated synthetic pilot. Real financial documents require the remaining controls below.

## Prioritized findings and changes

| Priority | Finding | Outcome |
| --- | --- | --- |
| P0 | Client-provided values could be labeled AI-extracted, and records followed the latest document. | Record creation now pins a document version. AI labeling requires matching original and reviewed values with literal page matches. Edited or unmatched values are labeled document-supported. Historical AI labels are downgraded. |
| P0 | Approved disclosure could change when underlying records or obligations changed. | Emergency approvals bind a scope digest and record IDs. Long-term grants bind selected records and obligations. Changed data requires fresh authorization. Document versions remain pinned for long-term grants. |
| P0 | Chunked requests could bypass the declared-length upload limit before multipart parsing. | A streaming ASGI boundary caps received mutation bodies before parsing. Proxy limits remain necessary for concurrency and connection protection. |
| P1 | Missing balances were counted as zero. | Incomplete asset or liability totals and net positions are shown as unknown. Allocation is labeled as known balances only when incomplete. |
| P1 | Model confidence and source references could suggest more certainty than warranted. | Literal page matches are displayed as review aids. Changed values lose the model estimate. Confidence is labeled uncalibrated. |
| P1 | Raw JSON and invalid decision buttons made continuity workflows hard to use. | Structured disclosure and guidance views replace raw JSON. Emergency decision buttons follow the request state. The landing page is the default entry. |

### Migration impact

Apply Alembic revision `0004` after taking a backup. It revokes existing emergency approvals and long-term grants that lack the new bindings. Owners must authorize them again. Historical records have no provable source version until relinked through a new record. Downgrading does not restore revoked permissions or historical AI labels.

## Product assessment

The passport connects declared assets, liabilities, insurance, investments and source documents. It provides an inventory and separate currency totals. It has limited value when records are stale or incomplete. Users should review balances and due dates with institutions. A future release should measure record freshness and completeness explicitly.

Extraction uses PDF text or OCR, a schema-validated model response, page references and user review. Literal matches can miss equivalent date formats and can match an unrelated occurrence. They do not establish that an amount belongs to the claimed field. No calibrated accuracy benchmark or live provider evaluation has been completed.

Temporary access uses verified contact membership, selected categories, owner approval, expiry and revocation. Long-term cases use separate grants, evidence and manual review. The owner can act as simulated reviewer. Neither path establishes legal incapacity or death. No AI model approves access.

The vault encrypts files and MFA secrets, checks hashes on download, and enforces owner or grant checks. Metadata remains in PostgreSQL and requires encrypted volumes and backups. Upload parsing has type and size checks, with no malware scanner or isolated parser worker.

## Verification

Five PostgreSQL integration tests passed. They exercise registration, authentication, MFA, logout, reset, expired sessions, record CRUD, dashboard totals, document upload and review, source binding, cross-user access, reminders, QR generation and decoding, emergency approval and expiry, changed scopes, contact revocation, long-term additional evidence, guidance, tasks and append-only audit behavior.

The scenario uses synthetic bank, loan, insurance and investment records. The QR image was decoded with a temporary ZXing test dependency. PDF text extraction was exercised. External email and LLM calls were stubbed. Live OCR, live model accuracy, actual hospitalization or accident verification, and real institutional procedures were not tested.

The frontend TypeScript/Vite build passed. Headless Edge smoke tests passed for public navigation, login return navigation and all workspace routes at desktop and 390-pixel mobile sizes. These checks cover rendering and horizontal overflow with an empty workspace, with no comprehensive visual, accessibility or interaction audit.

## Remaining issues and essential next actions

1. **Before real data** — perform an independent security assessment, deploy malware scanning and isolated document processing, verify TLS and encrypted storage, and rehearse backup recovery. Apply least-privilege database roles.
2. **Before relying on extraction** — evaluate real provider and OCR performance against a representative synthetic, labeled corpus. Measure field-level precision, missing-value rates and page accuracy. Add evidence highlighting and calibration before treating scores as probabilities.
3. **Before real continuity decisions** — obtain legal and institutional review of identity, authority, consent and evidence handling. Introduce independent reviewer controls and verified institution contacts where appropriate.
4. **For reliability** — replace in-process extraction with durable jobs and retries, monitor failures and mail delivery, add key rotation and MFA recovery, and test concurrent revocation and load.
5. **For usability** — expand browser tests to populated workflows, keyboard and screen-reader use, and error states. Review whether passport due dates and the separate obligation monitor cause duplicate entry.

## Security references

- [OWASP Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)
- [OWASP File Upload Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html)
- [OWASP LLM Prompt Injection](https://genai.owasp.org/llm2026/llm012026-prompt-injection/)

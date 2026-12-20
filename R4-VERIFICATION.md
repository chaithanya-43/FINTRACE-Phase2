# FINTRACE Phase 2 — R4 verification

## Initial audit

| Requirement | Existing implementation | Gap addressed |
| --- | --- | --- |
| R4.1 Role and case access | Argon2id registration, expiring PostgreSQL-backed sessions, case ownership and guest case tokens | Victim, helper and admin roles, explicit helper assignment, and a separate evidence-access permission |
| R4.2 Validation and limits | Pydantic inputs, basic upload signatures and size checks | Extra-field rejection, strict completion flags, file validation, safe failures, and shared rate limits |
| R4.3 Evidence protection | Encrypted PostgreSQL storage, SHA-256, timestamps and JSON responses selected by endpoint | Role-gated evidence and PDF access, no-store API responses, safe filenames and local environment configuration |
| R4.4 Audit | User-facing case activity, with an audit model in the earlier SQLAlchemy app | Phase 2 append-only audit records, transactional logging and an admin viewer |

## Implementation

- `backend/accounts.py` adds roles to existing accounts and resolves the current role from the database on every authenticated request. Hash-only opaque session tokens still expire after eight hours. Sign-out deletes the session. Existing accounts default to victim.
- `backend/protection.py` creates PostgreSQL helper assignments, audit events and shared request counters. `backend/main.py` applies role and case permissions, sanitizes errors, validates evidence, and adds the admin, assignment and helper-note APIs. `backend/tracking.py` adds helper notes to the case history.
- New routes include `GET /api/admin/users`, `PATCH /api/admin/users/{user_id}/role`, `GET /api/admin/cases`, `PUT /api/admin/cases/{case_id}/helper`, `GET /api/admin/audit`, and `POST /api/cases/{case_id}/helper-notes`. Existing case and evidence routes use the same authorization checks.
- `frontend/src/Admin.jsx` provides user roles, helper assignments and the audit viewer. `main.jsx` and `Tracking.jsx` integrate role-specific controls.
- The startup schema changes are additive. The upload record and its audit event commit together before OCR. Case creation, status changes, role changes and assignments commit with their audit events. Evidence downloads commit their audit event before returning bytes. Failed authorization and login attempts use a separate audit transaction. PostgreSQL rejects updates, deletes and truncation of audit rows through the application's normal SQL operations.
- `.env.example` documents configuration. `start.ps1` loads Phase 2 environment settings and starts Uvicorn with forwarded-header trust and request access logs disabled. No new dependencies were required.

## Verification

| Check | Result | Evidence |
| --- | --- | --- |
| Victim, helper and admin login | PASS | Three roles signed in. Wrong passwords, expired sessions and invalid tokens returned 401. Public registration rejected a supplied role. |
| Role, ownership and assignment | PASS | Wrong-role APIs returned 403. Another victim's cases and unassigned helper cases returned 404 to signed-in users. A helper's evidence access required a separate grant. Admins received 403 from case and evidence routes. |
| Input validation and safe errors | PASS | Invalid email, amount, status, resource ID, JSON, audit pagination, file content, size and filename cases were exercised. The app remained responsive. |
| Rate limiting | PASS | Login, registration, case creation, evidence upload, evidence download and admin requests returned 429 with a retry interval at the configured threshold. The window reset and a supplied forwarding header did not bypass the application counter. |
| Passwords and secret handling | PASS for the local rubric check | Argon2id and the sampled response and log checks passed. The existing evidence key was migrated into the ignored Phase 2 `.env`. A fresh launcher decrypted the same fictional upload and reproduced its original SHA-256 hash. The legacy key file was removed after verifying the saved value. |
| Evidence integrity and separation | PASS | Authorized retrieval preserved original bytes, SHA-256 and timestamps. The persisted ciphertext decrypted to the original file, and unauthorized evidence requests were rejected. |
| Audit creation and access | PASS | Login, case changes, assignment, uploads, downloads and denied access generated persistent events. The admin API displayed actor, role, timestamp, action, resource and result. The database rejected changing an event. |
| Browser role and admin walkthrough | PASS for the checked paths | Chrome opened the victim's case and the helper's assigned case and evidence tab. The unassigned demo case was absent. The admin dashboard displayed actor, role, timestamp, action, resource and result. The audit viewer paginated and filtered evidence uploads by action, user and date. |

The isolated security run passed **54 numbered scenarios** and **3 additional rate-limit checks**. It also confirmed that the evidence-access toggle accepts actual JSON booleans and rejects string values. The report is `.local/r4-test-results.json`. The runner creates and drops its own database. To rerun the security checks and the isolated regression suites, use:

```powershell
.\.venv\Scripts\python.exe tests/check_r4.py
.\.venv\Scripts\python.exe tests/check_r4.py --regression-only
npm.cmd --prefix frontend run build
```

The account, R3 lifecycle, R1/R2 benchmark, and screenshot regression suites passed against a separate disposable database. The runner allows sufficient login and registration requests for the fixtures that share one loopback IP. The dedicated R4 suite verifies the rate limits separately. The benchmark matched **72/72** OCR fields and checked the filenames, timestamps and hashes for all 24 evidence files in the index PDF. The run summaries are `.local/r4-regression-results.json` and `.local/r4-regression/mc2/mc2-results.json`.

## Live demo

The local demo uses fictional `fintrace.example.com` accounts because the email validator rejects the suggested `.local` domain. Temporary passwords are in the ignored `.local/r4-demo-credentials.json` file.

1. Sign in as the victim. Open case **02CE81D3** and inspect its uploaded evidence and timestamp.
2. Sign in as the helper. **Assigned cases** shows **02CE81D3**. The separate fictional case **E65F552C** is absent. In the verified HTTP run, the helper downloaded the assigned original, received 404 for the unassigned case, and received 403 from the admin audit API.
3. Sign in as the admin and open **Administration → Audit log**. Filter by `evidence_uploaded` to show the persisted event. The live check confirmed the event matched the synthetic file ID and victim role.
4. Demonstrate 429 with the isolated security runner. It checks the response and retry interval using controlled requests.

## Findings and scope

- **High, addressed.** The old Phase 2 API had no helper/admin permission boundary. Roles and case assignments are now checked on the server, and administrative access carries no default evidence permission.
- **Medium, addressed for the local app.** The old API had no request limit. The PostgreSQL counters are shared by workers. Login and registration use the direct peer IP, while signed-in protected operations use the account. The local launcher ignores client forwarding headers. A deployment behind a trusted reverse proxy needs its own configuration and verification for client IP handling.
- **Medium, addressed for application audit access.** The former case activity list could not substantiate administrator and evidence actions. The new event store is append-only through normal app/database operations. Database operators still have schema-level control.
- **Not verified.** Production proxy behavior, TLS configuration, and exhaustive secret scanning of repository history were outside the executed local checks. The tracked configuration filenames and known environment-file paths were inspected. No actual credential values are included here.

Guest intake remains available for R1 and R2. It returns a token scoped to its own case, and guest requests cannot access accounts, helper assignments or audit data.

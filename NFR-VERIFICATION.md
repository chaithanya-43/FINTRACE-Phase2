# FINTRACE Phase 2 NFR verification

## Baseline and implementation

Phase 2 runs on React/Vite, FastAPI, Psycopg, and PostgreSQL. Before this work it had a Windows launcher and separate R1–R5 verification scripts. It lacked a backend coverage gate, unified test command, production-build browser benchmark, and launcher-owned shutdown. No Phase 2 CI test workflow was present. The first clean startup attempt also exposed a Windows PowerShell issue where redirected stderr from the expected first-run import failure stopped startup before dependency installation. The launcher now handles these probes by exit code.

The changes stay in `FINTRACE-Phase2` and reuse the existing OCR, R3, R4, and Lighthouse checks. The disposable database harness creates a fresh database per run and shuts down its API before dropping that database. The test command runs Python coverage over the entire Phase 2 backend directory, including the evidence, guidance, transaction extraction, tracking, access control, and audit modules. It fails on test failures or coverage below 60%.

## Authentication investigation

The reported `/api/v1/auth/login` endpoint belongs to the earlier prototype. Its existing authentication suite passed **8 of 8** tests on a newly created PostgreSQL database. The checks included registration, valid login, identity retrieval, and a `401` for a wrong password. The code checks account status before issuing a JWT. The original manual account was unavailable for reproduction, so the exact cause of its `401` remains unverified.

Phase 2 uses `/api/auth/login` and expiring opaque database sessions instead of the earlier JWT path. Registration, case-insensitive email login, Argon2id password verification, authenticated identity, expiry, and revocation were verified through the existing authorization scenarios and the new authenticated workflow. No login behavior changes were needed.

## Automated results

| Verification | Total | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: | ---: |
| Phase 2 pytest tests | 11 | 11 | 0 | 0 |
| R4 assertions within the Phase 2 suite | 57 | 57 | 0 | 0 |
| Earlier prototype authentication tests, separate run | 8 | 8 | 0 | 0 |

Python backend statement coverage was **92.86%**, or 728 of 784 statements. The authenticated integration test registered and logged in a victim, retrieved identity, opened a UPI case, uploaded a generated PNG, verified its extracted UTR, SHA-256 hash, timestamp and original bytes, completed a follow-up, closed the case, and retrieved its history. The R1–R4 regressions also exercised case age and recurring patterns, bank and police responses, evidence PDF export, file rescan, rate limits and the audit log.

The isolated R5 browser run also passed, with **12 Lighthouse accessibility snapshots at 100/100**. The clean-copy rerun reproduced all 11 passing pytest results and the same coverage.

Machine-readable results are in `.local/nfr/tests.xml` and `.local/nfr/coverage.xml`. The coverage browser report is `.local/nfr/coverage-html/index.html`.

## Page-ready performance

Measurements use a production frontend build on Windows with Python 3.14.4, Node.js 24.15.0, and Chrome 159 at 1365 × 900 with cache disabled. The frontend and API run on loopback, with a disposable PostgreSQL database populated with 12 cases, three recurring payees and one OCR-processed receipt. Timing starts immediately before navigation or a workspace click and ends when the main heading and its view-specific content are visible. The threshold is **P95 below 2,000 ms with zero failed navigations**. With ten measurements per view, nearest-rank P95 is also the maximum. These times cover opening the page or view. Evidence upload and OCR execution are measured separately by the OCR benchmark.

| View | Runs | Average (ms) | Median (ms) | P95 (ms) | Max (ms) | Failures |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Login | 10 | 87.8 | 84.4 | 131.4 | 131.4 | 0 |
| Registration | 10 | 86.1 | 84.8 | 99.8 | 99.8 | 0 |
| Home | 10 | 94.0 | 84.9 | 194.0 | 194.0 | 0 |
| Saved cases and analytics | 10 | 196.6 | 192.5 | 278.8 | 278.8 | 0 |
| Case creation form | 10 | 43.5 | 41.6 | 55.9 | 55.9 | 0 |
| Case details | 10 | 176.1 | 168.4 | 249.7 | 249.7 | 0 |
| Evidence vault | 10 | 34.3 | 30.1 | 70.6 | 70.6 | 0 |
| Complaint draft | 10 | 34.0 | 32.2 | 64.5 | 64.5 | 0 |
| Case activity | 10 | 172.9 | 168.0 | 197.4 | 197.4 | 0 |
| Admin dashboard | 10 | 502.5 | 516.3 | 543.0 | 543.0 | 0 |

The [performance script](performance.ps1) writes `.local/nfr/performance.json`. The repeat run from the clean source copy also passed all 100 navigations. Its slowest P95 was 653.4 ms on the admin dashboard. This is single-user local performance. It provides no latency result for a remote network or concurrent traffic.

## Commands

```powershell
.\start.ps1
.\start.ps1 -Stop
.\test.ps1
.\test.ps1 -Browser
.\performance.ps1
```

## Setup verification and outstanding scope

A fresh source copy on this Windows host started with no project Python environment, Node dependency folders, existing build, or local application configuration. The run supplied an explicit disposable PostgreSQL connection and a generated evidence key. Windows PowerShell 5 installed the dependencies, initialized the schema, launched both services and served the frontend and proxied API. A scripted smoke check registered a fictional victim, signed in, created a UPI case and reopened it. `start.ps1 -Stop` made both test ports stop responding. The existing demo preview stayed available on its original ports.

The first clean-copy test run stopped at an R4 check because the verification copy omitted `.gitignore`, which the check reads. After restoring it, the full test command and the production page benchmark passed. The pytest fixture now keeps the database connection string out of its failure summary. The completed setup evidence is `.local/nfr/clean-verification.json`.

| Requirement | Target | Actual | Status |
| --- | --- | --- | --- |
| NFR-1 Performance | P95 <2 seconds | Slowest P95 653.4 ms across both runs, 200 successful navigations | PASS |
| NFR-2 Coverage | ≥60% | 92.86% backend statement coverage | PASS |
| NFR-3 Integration | At least one passing real workflow | Authenticated UPI workflow reached persisted closure and readable history | PASS |
| NFR-4 Setup | One startup command | Fresh source install, readiness, and managed shutdown verified | PASS |

Separate-machine verification is **NOT VERIFIED**. The clean source copy used this host's Windows installation, toolchain, package caches and PostgreSQL service. A teammate can repeat the documented commands on a second machine. Remote-network latency and concurrent traffic are outside the measured single-user performance conditions. The suite also emitted low-severity upstream Python 3.14 deprecation warnings from FastAPI, Starlette and Uvicorn.

## Files changed

| Path | Purpose |
| --- | --- |
| `start.ps1`, `frontend/vite.config.js` | Prerequisite and environment checks, service ports, readiness and managed shutdown |
| `test.ps1`, `pytest.ini`, `.coveragerc`, `backend/requirements-dev.txt` | One-command test and coverage reporting |
| `tests/runtime.py`, `tests/test_nfr.py` | Disposable PostgreSQL lifecycle, regression test integration and the authenticated case workflow |
| `tests/check_r4.py` | Read documented test database settings from the environment and Phase 2 configuration |
| `tests/browser_nfr.py`, `frontend/check-r5.mjs` | Run the existing R5 browser flow on an isolated app with a fresh OCR fixture |
| `performance.ps1`, `tests/benchmark_nfr.py`, `frontend/check-performance.mjs` | Production browser benchmark, fixture population, readiness assertions and threshold |
| `.env.example`, `.gitignore`, `README.md`, `NFR-VERIFICATION.md` | Configuration, artifact handling, instructions and verification results |

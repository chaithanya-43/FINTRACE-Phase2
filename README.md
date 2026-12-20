# FINTRACE Phase 2

**Team** VISIONARY CODERS · HWA26-J2RZ  
FINTRACE helps victims of UPI, card, loan-app, and investment fraud prepare a response plan and complaint, preserve evidence, and follow a case to closure. The React/Vite frontend uses one FastAPI service, PostgreSQL for cases and audit data, and local Tesseract.js OCR. Phase 2 uses the `fintrace_phase2` schema and applies its startup DDL in a transaction.

## Run the fresh implementation

On Windows, install Python 3.12–3.14, Node.js 22.19 or later with npm, and PostgreSQL 16. Chrome is used for the optional Lighthouse checks.

Create a PostgreSQL database for FINTRACE and a role that can connect and create schemas in that database. Copy .env.example to .env and set PHASE2_DATABASE_URL to your PostgreSQL connection string. Leave PHASE2_EVIDENCE_KEY blank on the first run of an empty database. The launcher will generate its key. Keep .env private so the same key can be used to read evidence after restart.


```powershell
.\start.ps1
```

The launcher prepares missing Python and Node dependencies, checks the database connection and evidence key, starts the API and frontend, and prints their URLs. Separate process settings take precedence over `.env`. Request limits use the `PHASE2_LIMIT_*` values in `.env.example`.

The UI runs at [http://127.0.0.1:5181](http://127.0.0.1:5181/) and proxies to the API on port 8011. Stop the services started by this command with `.\start.ps1 -Stop`. Use `-ApiPort` and `-WebPort` for another port pair, and pass that same `-WebPort` to the stop command. Startup logs are `.local/api-<port>.err.log` and `.local/web-<port>.err.log`. For a port conflict, stop the managed session or choose different ports. If the database connection fails, confirm PostgreSQL is running and check the configured database and role.

Use [Create account](http://127.0.0.1:5181/signup) or [Sign in](http://127.0.0.1:5181/login) to save cases to your account. Signed-in cases reopen from another browser when you use the same account. Guest cases remain available in the browser that created them. If you want to keep those cases with your account, choose **Move browser cases to this account** in **Saved cases**. Passwords use Argon2id, and signed-out sessions are revoked.

## Prototype status

| Area | Status |
| --- | --- |
| R1 Guided response | All four fraud types have tailored guidance, deadlines, editable drafts, and a step-by-step guide with audio for each timeline step. |
| R2 Evidence | Encrypted uploads, OCR suggestions, and a downloadable evidence index. The latest synthetic OCR benchmark matched 72 of 72 labeled fields. |
| R3 Case tracking | Case status, follow-ups, dated bank and police responses, case-age insights, and recurring payees and apps are available. |
| R4 Roles and protection | Victim, helper and admin roles, explicit assignments and evidence permissions, shared rate limits, and admin audit history. See [R4 verification](R4-VERIFICATION.md). |
| R5 Language and accessibility | English, Telugu and Hindi UI, first-action read-aloud, 360 px layouts, and a replayable four-step guide. See the R5 verification below. |
| NFR Tests and setup | One-command startup, automated coverage, real integration, and browser page-ready benchmarking. See [NFR verification](NFR-VERIFICATION.md). |

Evidence bytes are encrypted before they are stored in PostgreSQL, in a separate table from the cases. The upload and its metadata save in one database transaction. Use synthetic demo data.

Open any title on the **Response plan** to see its deadline, three short instructions, and relevant reporting links or case shortcuts. **Listen to this step** and **Listen slowly** read those instructions in the selected language. The guide uses pre-generated local audio made with the same model as the first-action clips. The [manual testing checklist](MANUAL-TESTING.md) covers each R1–R5 and NFR check with expected results.

## Fraud-type suggestion

In **Report fraud**, expand **Not sure which fraud type to choose?** and enter an English description. **Suggest fraud type** uses TF-IDF and Logistic Regression. **Use this type** updates the editable selection. The questionnaire answers still control the response plan. The built-in benchmark separates known-category test accuracy, shown suggestions, and ambiguous cases referred for review. See the [fraud-type verification report](FRAUD-ML-VERIFICATION.md) and the [synthetic CSV](datasets/fraud-type-synthetic.csv).

Retrain with `.\.venv\Scripts\python.exe -m pip install -r backend/requirements-train.txt`, then run `.\.venv\Scripts\python.exe tests/train_fraud_type.py`. The training script regenerates the seeded scenario splits, CSV, exported model, and benchmark from the versioned scenario file. The API uses the bundled model coefficients without loading a training library or a serialized Python object.

## NFR tests and performance

Set `PHASE2_TEST_DATABASE_URL` in your shell to use a separate PostgreSQL connection for verification. Its role needs `CREATEDB` and the tests create and drop uniquely named databases. Without this setting, the runner uses the configured Phase 2 connection to create a new database for the tests. Use a development PostgreSQL instance.

```powershell
.\test.ps1
.\test.ps1 -Browser
.\performance.ps1
```

`test.ps1` installs missing test dependencies, runs the Phase 2 backend, integration and R1–R4 regression tests, and enforces 60% Python backend statement coverage. The browser option also runs the R5 journey and captures Lighthouse accessibility snapshots. Reports are `.local/nfr/tests.xml`, `.local/nfr/coverage.xml`, `.local/nfr/coverage-html/index.html`, and `.local/r5-verification/lighthouse.html`.

`performance.ps1` builds the frontend, seeds a disposable database with fictional cases, and measures ten runs per view in a headless browser at 1365 × 900 with cache disabled. Timing starts immediately before a navigation or workspace action and ends when the main heading and the view's relevant content are visible. The script reports average, median, nearest-rank P95, maximum, and failed navigations in `.local/nfr/performance.json`. The gate requires P95 under 2 seconds and zero failed navigations. OCR upload time is a separate benchmark. Set `FINTRACE_CHROME` to the browser executable if the default location does not exist.

Create a victim through signup. To provision the first admin for a local demo, register a separate fictional account, set `PHASE2_DATABASE_URL` in the current shell, then run `.\.venv\Scripts\python.exe backend/bootstrap_admin.py admin@example.com`. Sign in as that admin to grant the helper role and assign a case. Keep credentials and evidence keys outside source control.

## Complaint and helper workspaces

| Who signs in | Workspace |
| --- | --- |
| Victim | **Saved cases**. Open a case and select **Complaint channels** to choose the bank, Cybercrime police, or RBI Ombudsman page. Each page prepares complaint text, records the reference received after filing, and shows the reply and next action. Recorded bank and police replies also appear under **Activity**. |
| Helper | **Assigned cases**. Opening a case takes the helper straight to **Activity** to write assistance notes and manage follow-ups. An administrator assigns the case and controls evidence access separately. |
| Administrator | **Administration**. Assign helpers, manage roles, and review audit events. |
| Fictional bank, police, or RBI user | A channel-specific **practice inbox**. Each request uses a fixed fictional scenario and stores a reply that the victim can check in **Complaint channels**. |

File actual complaints through the relevant official organization and record the acknowledgement in FINTRACE. To demonstrate the separate practice flow, register a fictional account under `@fintrace.example.com` and give it one of the three authority demo roles through **Administration**. Start a practice request from a victim account. Sign in as the matching authority demo user, reply, and return as the victim to check it.

To verify account behavior, install `backend/requirements-dev.txt` and run:

```powershell
.\.venv\Scripts\python.exe tests/check_accounts.py
```

## Run the MC‑3 case-tracking checks

```powershell
.\.venv\Scripts\python.exe tests/check_r3.py
node frontend/check-tracking.mjs
```

In a fictional case, open **Activity**, set the status, and add a dated follow-up. Log a bank reply and a police reply, mark the follow-up complete, then set the case to **Closed**. Go to **Saved cases** to see the open counts and recurring payee and app names. Patterns use cases visible to the signed-in account or saved in the current guest browser. Day 30 is included in **8–30 days**. Closed cases are excluded from the age counts.

## Run the MC‑2 checks

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe tests/check_mc2.py --seed 20261220
```

The test creates fictional cases for all four fraud types across the three payment outcomes, then uploads 24 labeled PNG, JPEG, and scanned PDF fixtures. OCR is scored as exact matches over 72 known fields, with totals for UTR/reference, amount, and document ID. The checker saves `.local/mc2-results.json` and verifies every file name, UTC timestamp, and SHA‑256 digest in `.local/mc2-evidence-index.pdf`.

Each run also writes a `synthetic-dataset` folder under its output directory. It includes the 12 fictional incident payloads in `incidents.json`, the 24 uploadable evidence files, and their expected OCR values and SHA‑256 hashes in `ocr-labels.csv`. Add `--dataset-only` to generate these files without running the app.

The latest verification run with seed `20261220` scored **72/72 (100%)** on synthetic fixtures. References, amounts, and document IDs each matched 24/24. The exported PDF contained all 24 evidence entries across two pages.

The **OCR benchmark** in the Evidence vault shows overall and per-field exact matches, plus the median and 95th-percentile scan times measured across the same 24 files. The scan timer includes image preparation, starting and running Tesseract, and extracting fields. Upload transfer and database writes are outside the timer. A new upload shows its measured scan time and detected fields. The benchmark uses labeled synthetic files and the numbers may vary on other devices or uploads.

Refresh the benchmark displayed in the app using a disposable PostgreSQL database:

```powershell
.\.venv\Scripts\python.exe tests/check_r4.py --regression-only --benchmark-summary frontend/src/ocr-benchmark.json
```

Run `.\.venv\Scripts\python.exe tests/check_transaction_screenshots.py` to verify payment screenshot layouts, WebP, PDFs, and saving confirmed transaction details. The test creates fictional uploads and writes its results to `.local/transaction-screenshots/results.json`.

For the live demo, open a new case, leave the UTR blank, and upload a synthetic receipt in **Evidence vault**. The local English OCR model scans images or the first three pages of a PDF and suggests labeled payment details. In **Uploaded files**, choose **Review suggestions** beneath the receipt, correct the amount or reference as needed, then choose **Confirm payment details**. Under **Export evidence index**, choose **Download index PDF**. The PDF lists all uploaded filenames, upload times in UTC, and SHA‑256 digests.

The report form and response plan show urgent official reporting options. For the demo, point to the bank or issuer instructions, **1930**, and the national portal without making a live complaint. The response plan shows RBI CMS separately for eligible escalations, lender grievance officers for regulated loan-app complaints, and SEBI SCORES for eligible securities grievances. [National Cyber Crime Reporting Portal](https://cybercrime.gov.in/Webform/Index.aspx) · [RBI Ombudsman FAQ](https://rbi.org.in/commonman/English/Scripts/FAQs.aspx?Id=3407) · [SEBI SCORES FAQ](https://scores.sebi.gov.in/faqs)

## R5 language and accessibility verification

Select **English**, **తెలుగు** or **हिन्दी** in the header or welcome guide. A language change stays on the current screen and keeps entered data. **Listen to the first action** plays a bundled clip for the selected language, fraud type, and outcome. Use **Listen slowly** for slower playback or **Read the spoken instruction** for the same text. The app falls back to a matching local browser voice if the clip fails. **Help** replays the four-step guide.

The clips use fixed instructions from `frontend/src/locales/spoken-actions.tsv`. They were generated with Oomni's Apache-2.0 Mithi v1 Edge model and normalized with FFmpeg. The deployed app serves the finished clips directly. [Mithi v1 Edge model and credits](https://huggingface.co/Oomni/mithi-v1-edge)

The web interface, guidance and untouched generated complaint drafts are translated. Existing user text, original evidence files, case IDs and transaction references keep their values. The OCR benchmark still uses the English recognition model. The evidence index is exported in its existing format.

To reproduce the 360 px Chrome flow and Lighthouse accessibility snapshots, start FINTRACE and run these commands from Phase 2. The isolated regression generates the synthetic OCR receipt used in the browser flow. Set `FINTRACE_CHROME` if Chrome is installed in a different location.

```powershell
.\.venv\Scripts\python.exe tests/check_r4.py --regression-only
npm.cmd install --prefix .local/r5-tools --no-save --no-package-lock lighthouse@13.9.1 puppeteer-core@26.3.0
node frontend/check-r5.mjs
```

The Lighthouse HTML report and scores are under `.local/r5-verification`. Add `--demo-roles` to the test command to also check the existing fictional helper and admin accounts at phone width.

## MC‑1 talk track

### 1. Problem statement

After a suspected financial fraud, a victim has to work out what to do first, collect evidence, explain the incident to different organizations, and keep track of their replies. Those tasks are spread across apps and channels, and the victim may be stressed or missing details like the transaction reference. Our problem is how to help someone move from a confusing incident to an organized response they can act on and follow up.

### 2. Our approach

FINTRACE asks a few plain-language questions about what happened, what kind of payment was involved, and whether the victim approved it. The victim can continue with the details they know. From one case, the app produces a prioritized timeline, keeps evidence together, and prefills an editable complaint draft. The victim reviews the draft before submitting it themselves. They can return to the same case to log replies and see what is still due.

### 3. Architecture

We chose React for the mobile-first web interface, FastAPI for the application logic, and PostgreSQL for cases, drafts, follow-ups, and audit records. Evidence files go into a separate private, encrypted file store. The guide, evidence vault, complaint drafts, and case tracking are modules within one backend. That lets five people own different parts while we run and test one application. We are starting fresh so everyone can explain the flow from screen to database, using a stack we already know how to run.

### 4. Expected output

Imagine a victim approved a ₹2,500 UPI payment after being deceived. They report it without the UTR. FINTRACE shows their next step and a timeline, then opens a complaint draft with the amount and incident filled in. When they upload a receipt, the app suggests the UTR from the image and asks them to confirm it. The evidence index lists the receipt with its timestamp and hash. Later, the victim can reopen the case and log a response.

Show the sample below as the **target output**. Call a feature live only if your team can run it at MC‑1.

## Architecture diagram

```mermaid
flowchart LR
    Victim["Victim, helper, or admin"] --> Web["React web app"]
    Web --> API["FastAPI"]
    subgraph Backend["One backend"]
        API --> Guide["Questionnaire and response rules"]
        API --> Vault["Evidence vault, OCR, and index PDF"]
        API --> Cases["Cases, complaint drafts, and follow-ups"]
        API --> Access["Roles, validation, and audit"]
    end
    Guide --> DB[("PostgreSQL")]
    Vault --> DB
    Vault --> Files["Private encrypted file store"]
    Cases --> DB
    Access --> DB
```

## What to show on screen

**Sample output · Fictional UPI case · Phase 2 design**

| What the victim sees | Example |
|---|---|
| Case summary | UPI fraud · ₹2,500 · Payment approved after deception |
| Recommended next step | Contact the payment provider to report the incident. In this demo, the timeline marks the step **Do now**. |
| Follow-up | Record the provider’s reference and track the reply in the same case. |
| Complaint draft | The payment amount and incident description are filled in. The UTR is marked **Not provided** until the victim confirms it. |
| Evidence | `upi-receipt.png` · Upload timestamp · SHA-256 hash shown in the evidence index PDF · OCR suggestion awaiting confirmation |
| Case status | Open · Next follow-up visible when the victim returns |

## Likely mentor questions

- **Why make the UTR optional?** The victim may need guidance before finding the receipt. They can add the reference to the case later.
- **Why one backend?** The roadmap, evidence, drafts, and follow-ups all belong to the same case. Keeping them in one FastAPI app gives us one place to enforce access and a simpler setup to demo and test.
- **How will you protect evidence?** Authenticate the user, check their role and access to the case, encrypt files at rest, and record critical actions in an audit trail. The SHA-256 hash lets us verify file integrity. OCR results require user confirmation.
- **What makes the UI accessible?** Show one clear next action, use plain-language questions, and design around 360 px from the start. Phase 2 adds English, Telugu, and Hindi, read-aloud for the key result, and replayable onboarding.
- **What will you prove at MC‑2?** Demonstrate a UPI case that produces a timeline and prefilled draft, then upload a synthetic receipt and export its evidence index. Show an encryption check and measure OCR accuracy against labeled synthetic samples.

## Tonight’s five owners

1. Questionnaire and case creation.
2. Response timeline and editable complaint draft.
3. Encrypted evidence upload, timestamp, and hash.
4. OCR, labeled fixtures, and evidence index PDF.
5. Frontend integration, accessibility checks, and second-laptop demo.

Each member commits before the Mentor Connect. Confirm with the mentor how to record the fresh implementation alongside the existing Phase‑1 baseline in GitHub.

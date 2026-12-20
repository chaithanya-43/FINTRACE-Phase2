# FINTRACE manual testing guide

Use fictional data throughout. Keep one main UPI case for R1–R3 and R5, and use the prepared demo accounts for the role checks. For external reporting links, verify the destination without submitting a report or placing a call.

## Start here

- Open [FINTRACE](http://127.0.0.1:5181/). If it is closed, run `./start.ps1` from Phase 2 in PowerShell.
- Use the [fictional accounts stored on this machine](.local/r4-demo-credentials.json), or follow the provisioning steps in the [README](README.md).
- Use the [labeled UPI receipt](.local/nfr/ocr-benchmark/synthetic-dataset/evidence/upi-sample-01.png) for the first upload. Its UTR is `418235613199`, its amount is ₹15,162.52, and its document ID is `DOC-693593`.
- Record each check as **Pass**, **Fail**, or **Not exercised**. For a failure, save the case ID, role, language, screen, and what you saw.

## R1 · Guided fraud response

| Check | Do this | Expected result |
| --- | --- | --- |
| Tailored questionnaire | Choose **Report fraud**, pick UPI and **I approved the payment**, add a fictional description, leave the UTR blank, and create the case. Also create one Card, Loan app, and Investment case. | Each case opens its own response plan. The first action matches the category and payment outcome. |
| Timeline and deadlines | In the UPI case, open each of the four step titles. Check **Do now**, **Within 2 hours**, and **Within 24 hours** against the timeline. Close a guide with **Close guide**, then another with Escape. | Each title opens its own guide with the same deadline as its timeline card, three numbered instructions, and relevant links or shortcuts. Closing a guide returns focus to that step. |
| Completion | Call no services during the test. Mark a fictional step complete, reload, and reopen the case from **Saved cases**. | The check mark and completed state stay saved. Opening and closing a guide leaves that state alone. |
| Complaint draft | Open the final step and choose **Open complaint draft**. Compare it with your answers, edit one line, save, and reopen. | The draft includes the entered details, shows missing facts as missing, and retains your edit. |
| Outcome and wording | Create a UPI case using **No money was lost**. Review both the first action and suspicious-contact guide. Check the landing screen, roadmap, and draft wording. | The first action focuses on securing the account, and the suspicious-contact guide offers the reporting link for that outcome. No screen promises money recovery. |

## R2 · Evidence vault

| Check | Do this | Expected result |
| --- | --- | --- |
| Upload and metadata | In the main UPI case, open the evidence step and choose **Open evidence vault**. Upload the supplied synthetic receipt and a second fictional screenshot or statement. | Both files show their names, upload times, and SHA-256 hashes. |
| OCR and review | On the supplied receipt, compare the OCR suggestions with the known UTR, amount, and document ID above. Choose **Review suggestions**, correct a value in the synthetic case, and confirm. | The detected values are visible or marked missing. The correction is saved to the case when confirmed. The synthetic benchmark panel shows the sample count and measured accuracy for the labeled set. |
| Original bytes and PDF | Download the original and run `Get-FileHash -Algorithm SHA256 "path-to-file.png"`. Compare it with the vault. Download **Evidence index PDF** and check each filename, timestamp, and hash against the vault. | The original hash matches, and the PDF contains every uploaded file. |
| Encryption at rest | Run `./test.ps1` and check that the R4 security regression passes. | The database check verifies that stored bytes are encrypted and decrypt to the exact original. The browser alone cannot check how PostgreSQL stores the bytes. |

## R3 · Case tracking and insights

| Check | Do this | Expected result |
| --- | --- | --- |
| Status and follow-ups | In **Activity**, set the main case to **In progress**, add a dated follow-up, mark it complete, and reload. | The case status, follow-up date, and completion checkbox are still saved. |
| Dated replies | In **Log a bank or police response**, save one fictional **Bank** reply and one **Police** reply with different dates. | **Case history** shows the correct source, date, and text for both. |
| Recurring payees and apps | In two cases under the same account, set the payee to `Demo Store` and app to `Demo Pay`. Open **Saved cases → Case insights**. | Both names appear in the corresponding recurring lists with a count of at least two. |
| Age and closure | Note the **0–7 days** count. Close one recently created test case. Compare the count again, then open the closed case and inspect its history. | The count drops by one and the case history remains readable. For the older buckets, use test cases **created** 8–30 and over 30 days ago. The deterministic `node frontend/check-tracking.mjs` check also verifies day 7/8 and 30/31 boundaries. |

## R4 · Roles, validation, evidence protection, and audit

| Check | Do this | Expected result |
| --- | --- | --- |
| Victim, helper, and admin | As victim, open your case and inspect the navigation. As helper, compare the assigned and unassigned demo cases. As admin, open **Administration** and try changing the helper's evidence grant on a fictional case. | Victim sees their own workspace. Helper sees assigned cases and needs the separate grant to view evidence. Admin sees role, assignment, and audit tools. The API test verifies a wrong-role request receives `403`. Restore the demo grant after testing. |
| Validation and rate limit | As victim, try to upload a small `.txt` file. For the rate-limit demo, run `./test.ps1` to exercise the controlled `429` checks, or use six intentionally incorrect sign-ins on a fictional local account within one fresh rate window and inspect **Network**. | The file is rejected, the configured limit returns `429`, and the app stays responsive. For the six-attempt example, the default login limit is five per window. |
| Financial evidence and secrets | Compare the downloaded original's hash with the vault. Check that the local key setting exists using `Select-String -Path .env -Pattern '^PHASE2_EVIDENCE_KEY=' -Quiet`. Run the ACL and encryption tests with `./test.ps1`. | The hash matches. PowerShell displays a boolean without revealing the key. Tests verify Argon2id hashes, encrypted evidence storage, and denial to an unauthorized account. |
| Audit trail | As victim, upload a fictional file and note the time. Sign in as admin and filter **Audit log** by `evidence_uploaded`. | The event shows the time in UTC, actor, role, action, resource, and result. Victim and helper accounts cannot read the audit log. |

### Complaint channels and authority demo

1. **Victim** · Open a fictional UPI case and choose **Complaint channels**. Select Bank, Cybercrime police, and RBI Ombudsman. Check that each prepares the appropriate complaint text and instructions. In the Bank tab, save a fictional acknowledgement, then record **Still unresolved**. **Review RBI escalation** should open the RBI tab with the bank reference. **Activity** should show the dated bank reply.
2. **Helper** · Sign in with the assigned helper account. Open an assigned case and check that **Activity** opens first. Add an assistance note and a follow-up. Sign back in as the victim and verify both are visible. Inspect the case list to check that it contains only assignments for that helper.
3. **Fictional authority** · In the victim case, select one channel and start a practice request. Sign in as the corresponding fictional Bank, Cybercrime, or RBI user to see the sample, then choose and save a reply. Sign back in as the victim, open the same channel, and select **Check practice reply**. The practice response appears in the practice section. The acknowledgement and official reply fields keep their existing values.

### Urgent account protection and repeat deductions

1. Start a fictional UPI report. Open **How to block my account or payments** and check that the instructions point to the bank’s official channels. Check the 1930 link without placing a call.
2. Under **Payment details**, enter an original amount and select **Add another deduction**. Enter a separate amount, date, and transaction reference. Check that both appear in the review, then create the case.
3. In **Complaint channels**, save a fictional bank acknowledgement. Open **Report another deduction**, enter a different amount, date, and reference, and save it. Check **Activity** and **Copy complaint packet** for both extra deductions. Reopen the case to confirm that the original amount, case ID, and bank acknowledgement are still present.

## R5 · Language, voice, small screens, and onboarding

| Check | Do this | Expected result |
| --- | --- | --- |
| Languages | Begin an English report, type a fictional description, then change to **తెలుగు** and **हिन्दी**. Open the response plan and evidence vault. Refresh and reopen your case. | Labels and instructions change language. Your text and IDs stay intact, and the language preference survives refresh. |
| Key result and step audio | In Telugu, click **Listen to the first action**. In a step guide, click **Listen to this step**, then **Listen slowly**. Close the guide while it is speaking. Repeat in Hindi and English. | You hear the correct language, and guide audio follows the numbered instructions. Slow playback works. Closing the guide stops its audio. Have a speaker of each language listen on the demo phone and explain the next action in their own words. |
| 360 px and keyboard | In Chrome device mode, set width to **360 px**. Open the roadmap, a step guide, evidence vault, saved cases, and admin audit. Use Tab and Escape through a guide. | The page fits without horizontal scrolling. The guide fits, scrolls vertically if needed, contains focus while open, and returns focus to its step when dismissed. Use `./test.ps1 -Browser` for the Lighthouse accessibility results. The target is at least 90. |
| Onboarding | Open FINTRACE in a fresh browser profile. Change language inside the welcome guide, skip or finish, reload, and use **Help** to replay it. | The guide has four steps, is skippable, remembers dismissal, and replays in the selected language. |

## NFR · Performance, automated tests, integration, and startup

| Check | Do this | Expected result |
| --- | --- | --- |
| Page readiness | Run `./performance.ps1`. Open `.local/nfr/performance.json`. | Each measured view has a P95 below 2 seconds and zero failed navigations under the documented local conditions. |
| Automated tests and coverage | Run `./test.ps1 -Browser`. Open `.local/nfr/coverage-html/index.html`. | The command exits successfully, real API tests and the browser flow pass, and backend coverage is at least 60%. |
| Real journey | Register a fictional victim, sign in, create the UPI case, upload one receipt, add a follow-up, close the case, and reopen its history. | The same case contains the saved evidence, follow-up, closure, and history after reload. |
| One-command setup | On a prepared Windows machine with the documented prerequisites and database configuration, run `./start.ps1`. Open the UI and `/api/health`, then use `./start.ps1 -Stop` when testing is finished. | The launcher installs missing project dependencies, prints a responsive UI and API, and stops its managed services on command. |

## Optional · Fraud-type suggestion

In **Report fraud**, choose **Card** first, open **Not sure which fraud type to choose?**, and enter `Someone sent me a fake refund request and I approved it in my payment app.` The app suggests **UPI** and keeps **Card** selected until you choose **Use this type**. Expand **Fraud type benchmark** to see the synthetic scores. Then try `My balance looks wrong and I am not sure what happened.` The app asks you to choose manually.

The external links in the guide use the [National Cyber Crime Reporting Portal](https://www.cybercrime.gov.in/) and its [reporting FAQ](https://cybercrime.gov.in/Webform/FAQ.aspx).

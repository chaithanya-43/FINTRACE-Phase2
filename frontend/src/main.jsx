import { LanguageSwitch, LocaleProvider, useLocale } from "./i18n.jsx";
import { ReadAloud, WelcomeGuide, hasSeenGuide } from "./Accessibility.jsx";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { EscalationHelp, ReportingStepHelp, UrgentReporting } from "./Reporting.jsx";
import { CaseInsights, CaseStatus, CaseTracking, TrackingDate } from "./Tracking.jsx";
import Admin from "./Admin.jsx";
import FraudTypeSuggestion from "./FraudTypeSuggestion.jsx";
import StepGuide from "./StepGuide.jsx";
import { CaseDeductions, DeductionList, NewCaseDeductions, useDeductionText } from "./Deductions.jsx";
import ComplaintChannels from "./ComplaintChannels.jsx";
import AuthorityPractice, { authorityWorkspaces } from "./AuthorityPractice.jsx";
import ocrBenchmark from "./ocr-benchmark.json";
import "./styles.css";

const STORAGE_KEY = "fintrace.phase2.cases";
const SESSION_KEY = "fintrace.phase2.session";
const emptyReport = { fraud_type: "upi", outcome: "", amount: "", utr: "", description: "", additional_deductions: [] };
const fraudTypes = {
  upi: { label: "UPI", example: "For example, someone called claiming to be from a payment provider." },
  card: { label: "Card", example: "For example, you noticed an unfamiliar charge. Include the merchant shown on your statement if you know it." },
  loan_app: { label: "Loan app", example: "For example, a loan app demanded an advance fee. Include its name and what it asked you to do." },
  investment: { label: "Investment", example: "For example, a group promised high returns. Include the platform name and what you were asked to pay." },
};
const outcomes = [
  ["approved", "I approved the payment", "I was tricked or misled into sending money."],
  ["unrecognized", "I don’t recognize the payment", "The money left without my permission."],
  ["no_loss", "No money was lost", "I received a suspicious request, call, or message."],
];
const stepLabels = ["What happened", "Payment details", "Review report"];
const caseViews = [["plan", "Response plan"], ["complaints", "Complaint channels"], ["draft", "Complaint draft"], ["evidence", "Evidence vault"], ["activity", "Activity"]];
const transactionFields = [
  ["upi_transaction_id", "UPI transaction ID"],
  ["app_transaction_id", "Payment app transaction ID"],
  ["document_id", "Document or receipt ID"],
  ["recipient", "Recipient name"],
  ["sender", "Sender name"],
  ["bank", "Bank name"],
  ["transaction_date", "Transaction date", "date"],
  ["transaction_time", "Transaction time", "time"],
  ["payment_status", "Payment status"],
  ["payment_application", "Payment application"],
];

function Icon({ name, size = 20 }) {
  const paths = {
    shield: <><path d="M12 22s7-3 7-10V5l-7-3-7 3v7c0 7 7 10 7 10Z"/><path d="m9 12 2 2 4-4"/></>,
    arrow: <><path d="M4 12h15"/><path d="m13 6 6 6-6 6"/></>,
    file: <><path d="M13 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V10Z"/><path d="M13 3v7h7M8 14h8m-8 3h5"/></>,
    lock: <><rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 1 1 8 0v3m-4 4v3"/></>,
    clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
    check: <path d="m5 12 4 4L19 6"/>,
    upload: <><path d="M12 15V4m-5 5 5-5 5 5M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/></>,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

function getSavedCases() {
  try {
    const items = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
    return Array.isArray(items) ? items : [];
  } catch {
    return [];
  }
}

function getSession() {
  try {
    const data = JSON.parse(localStorage.getItem(SESSION_KEY) || "null");
    return data?.access_token && data?.account?.email ? data : null;
  } catch {
    return null;
  }
}

function storeSession(session) {
  try {
    if (session) localStorage.setItem(SESSION_KEY, JSON.stringify(session));
    else localStorage.removeItem(SESSION_KEY);
  } catch {
    // Keep the active session usable when storage is blocked.
  }
}

function workspaceForRole(role) {
  if (authorityWorkspaces[role]) return "authority";
  return { admin: "admin", helper: "helper" }[role] || "saved";
}

function startingScreen() {
  if (location.pathname === "/login") return "signin";
  if (location.pathname === "/signup") return "signup";
  const role = getSession()?.account.role;
  if (location.pathname === "/cases" || location.pathname === "/helper" || location.pathname === "/admin" ||
      Object.values(authorityWorkspaces).some(({ path }) => path === location.pathname)) {
    return role ? workspaceForRole(role) : location.pathname === "/cases" ? "saved" : "signin";
  }
  return "home";
}

function translatedDraft(text, t) {
  const sections = text.split("\n\n");
  const [subject, greeting, outcome, payment, facts] = sections;
  if (sections.length < 7 || !payment || !facts) return text;
  return [
    `${t("Subject")}: ${t(subject.slice("Subject: ".length))}`, t(greeting), t(outcome),
    payment.split("\n").map((line) => {
      const split = line.indexOf(": ");
      return `${t(line.slice(0, split))}: ${t(line.slice(split + 2))}`;
    }).join("\n"),
    `${t("What happened?")}\n${facts.slice("What happened:\n".length)}`,
    ...sections.slice(5, -2), t(sections.at(-2)), t(sections.at(-1)),
  ].join("\n\n");
}

async function api(path, { method = "GET", token, data } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  const multipart = data instanceof FormData;
  if (data && !multipart) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method, headers, body: multipart ? data : data && JSON.stringify(data),
    });
  } catch {
    throw new Error("FINTRACE couldn’t connect. Try again in a moment.");
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const detail = Array.isArray(payload?.detail) ? "Check the form details and try again." : payload?.detail;
    const error = new Error(typeof detail === "string" ? detail : "FINTRACE couldn’t complete the request. Try again.");
    error.status = response.status;
    throw error;
  }
  return response;
}

function App() {
  const { t, locale, currency, dateTime, deadline } = useLocale();
  const formatDeduction = useDeductionText();
  const [guideOpen, setGuideOpen] = useState(() => startingScreen() === "home" && !hasSeenGuide());
  const [saved, setSaved] = useState(getSavedCases);
  const [session, setSession] = useState(getSession);
  const [accountCases, setAccountCases] = useState([]);
  const [listBusy, setListBusy] = useState(false);
  const [screen, setScreen] = useState(startingScreen);
  const [step, setStep] = useState(0);
  const [report, setReport] = useState(emptyReport);
  const [caseData, setCaseData] = useState(null);
  const [activity, setActivity] = useState([]);
  const [token, setToken] = useState("");
  const [view, setView] = useState("plan");
  const [stepGuide, setStepGuide] = useState(null);
  const [draft, setDraft] = useState("");
  const [reference, setReference] = useState("");
  const [caseAmount, setCaseAmount] = useState("");
  const [reviewFile, setReviewFile] = useState(null);
  const [confirmedFile, setConfirmedFile] = useState(null);
  const [upload, setUpload] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const role = session?.account.role || "victim";
  const workspace = workspaceForRole(role);
  const workspaceLabel = authorityWorkspaces[role]?.title || { admin: "Administration", helper: "Assigned cases", saved: "Saved cases" }[workspace];
  const visibleViews = caseViews.filter(([id]) =>
    (id !== "evidence" || caseData?.can_view_evidence !== false) && (id !== "complaints" || role !== "helper"));
  const caseId = caseData?.id;
  const accountToken = session?.access_token;
  const complaintRequest = useCallback((path, options) => api(`/cases/${caseId}${path}`, { ...options, token }).then((response) => response.json()), [caseId, token]);
  const practiceRequest = useCallback((path, options) => api("/authority-practice" + path, { ...options, token: accountToken }).then((response) => response.json()), [accountToken]);
  const title = useRef(null);
  const fileInput = useRef(null);
  const guideTrigger = useRef(null);

  useEffect(() => {
    title.current?.focus();
  }, [screen, step, view]);

  useEffect(() => {
    const path = { saved: "/cases", helper: "/helper", admin: "/admin", authority: authorityWorkspaces[role]?.path }[screen];
    if (path && path !== location.pathname) history.replaceState(null, "", path);
  }, [screen, role]);

  useEffect(() => {
    if (screen !== "saved" && screen !== "helper") return;
    let active = true;
    setListBusy(true);
    const batches = Array.from({ length: Math.ceil(saved.length / 100) }, (_, index) => saved.slice(index * 100, (index + 1) * 100));
    const load = session
      ? api("/cases", { token: session.access_token }).then((response) => response.json())
      : Promise.all(batches.map((batch) => api("/cases/browser", {
        method: "POST", data: { cases: batch.map(({ id, token }) => ({ id, token })) },
      }).then((response) => response.json()))).then((groups) => {
        const tokens = new Map(saved.map(({ id, token }) => [id, token]));
        return groups.flat().map((item) => ({ ...item, token: tokens.get(item.id) }));
      });
    load.then((records) => { if (active) setAccountCases(records); })
      .catch((reason) => {
        if (!active) return;
        if (reason.status === 401) {
          storeSession(null);
          setAccountCases([]);
          setSession(null);
          navigate("signin");
          setError("Your session expired. Sign in to reopen your cases.");
        } else {
          setError(reason.message);
        }
      })
      .finally(() => { if (active) setListBusy(false); });
    return () => { active = false; };
  }, [screen, session, saved]);

  function clearFeedback() {
    setError("");
    setNotice("");
  }

  function navigate(destination, nextRole = role) {
    clearFeedback();
    setScreen(destination);
    const path = { signin: "/login", signup: "/signup", admin: "/admin", saved: "/cases", helper: "/helper",
      authority: authorityWorkspaces[nextRole]?.path }[destination] || "/";
    if (location.pathname !== path) history.replaceState(null, "", path);
  }

  function beginReport() {
    setReport(emptyReport);
    setStep(0);
    navigate("report");
  }

  async function perform(action) {
    clearFeedback();
    setBusy(true);
    try {
      await action();
      return true;
    } catch (reason) {
      if (reason.status === 401 && session && !["signin", "signup"].includes(screen)) {
        storeSession(null);
        setSession(null);
        setAccountCases([]);
        setCaseData(null);
        navigate("signin");
        setError("Your session expired. Sign in to continue.");
        return false;
      }
      setError(reason.message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  function showCase(record, accessToken, initialActivity = null) {
    setActivity(initialActivity || []);
    setReviewFile(null);
    setConfirmedFile(null);
    setCaseData(record);
    setToken(accessToken);
    setDraft(record.draft);
    setReference(record.incident.utr);
    setCaseAmount(record.incident.amount ?? "");
    setUpload(null);
    setView(initialActivity ? "activity" : "plan");
    setStepGuide(null);
    navigate("case");
  }

  function submitReport(event) {
    event.preventDefault();
    clearFeedback();
    if (step < 2) {
      setStep(step + 1);
      return;
    }
    perform(async () => {
      const result = await api("/cases", {
        method: "POST",
        token: session?.access_token,
        data: { ...report, amount: report.amount || null, utr: report.utr.trim() },
      });
      const { access_token: accessToken, ...record } = await result.json();
      showCase(record, session?.access_token || accessToken);
      if (session) return;
      const items = [{ id: record.id, token: accessToken, created_at: record.created_at, fraud_type: record.incident.fraud_type }, ...saved];
      setSaved(items);
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
      } catch {
        setError("This browser couldn’t save access to the case. Keep this tab open.");
      }
    });
  }

  function openCase(item) {
    perform(async () => {
      const accessToken = session?.access_token || item.token;
      const path = `/cases/${item.id}`;
      const [record, initialActivity] = await Promise.all([
        api(path, { token: accessToken }).then((response) => response.json()),
        role === "helper" ? api(path + "/activity", { token: accessToken }).then((response) => response.json()) : null,
      ]);
      showCase(record, accessToken, initialActivity);
    });
  }

  function submitAuth(details) {
    perform(async () => {
      const response = await api(screen === "signup" ? "/auth/register" : "/auth/login", { method: "POST", data: details });
      const next = await response.json();
      setAccountCases([]);
      setCaseData(null);
      setSession(next);
      storeSession(next);
      navigate(workspaceForRole(next.account.role), next.account.role);
    });
  }

  function signOut() {
    perform(async () => {
      await api("/auth/logout", { method: "POST", token: session.access_token });
      storeSession(null);
      setSession(null);
      setAccountCases([]);
      setCaseData(null);
      setToken("");
      setDraft("");
      setReference("");
      setCaseAmount("");
      setUpload(null);
      setReport(emptyReport);
      setListBusy(false);
      navigate("home");
    });
  }

  function moveCases() {
    perform(async () => {
      const response = await api("/auth/claim-cases", {
        method: "POST", token: session.access_token,
        data: { cases: saved.slice(0, 100).map(({ id, token: guestToken }) => ({ id, token: guestToken })) },
      });
      const { claimed } = await response.json();
      const remaining = saved.filter(({ id }) => !claimed.includes(id));
      setSaved(remaining);
      localStorage.setItem(STORAGE_KEY, JSON.stringify(remaining));
      setAccountCases(await (await api("/cases", { token: session.access_token })).json());
      setNotice(claimed.length ? { message: claimed.length === 1 ? "Moved {count} case to your account." : "Moved {count} cases to your account.", values: { count: claimed.length } } : "No browser cases could be moved.");
    });
  }

  function caseRequest(path, options = {}) {
    return api(`/cases/${caseData.id}${path}`, { ...options, token });
  }

  function changeView(nextView) {
    clearFeedback();
    setStepGuide(null);
    setView(nextView);
    if (nextView === "activity") {
      perform(async () => setActivity(await (await caseRequest("/activity")).json()));
    }
  }

  function closeStepGuide() {
    setStepGuide(null);
    requestAnimationFrame(() => guideTrigger.current?.focus());
  }

  function saveTracking(data) {
    return perform(async () => {
      const response = await caseRequest("/tracking", { method: "PATCH", data });
      setCaseData(await response.json());
      setActivity(await (await caseRequest("/activity")).json());
      setNotice("Case details saved.");
    });
  }

  function saveActivity(path, method, data, message) {
    return perform(async () => {
      const response = await caseRequest(path, { method, data });
      setActivity(await response.json());
      setNotice(message);
    });
  }

  function toggleStep(id, completed) {
    perform(async () => {
      const response = await caseRequest(`/steps/${id}`, { method: "PATCH", data: { completed } });
      setCaseData(await response.json());
    });
  }

  function saveDraft(event) {
    event.preventDefault();
    perform(async () => {
      const response = await caseRequest("/draft", { method: "PATCH", data: { text: draft } });
      const updated = await response.json();
      setCaseData(updated);
      setDraft(updated.draft);
      setNotice("Complaint draft saved.");
    });
  }

  function saveReference(event) {
    event.preventDefault();
    savePaymentDetails(reference, caseAmount);
  }

  function saveDeduction(id, details) {
    return perform(async () => {
      const response = await caseRequest(`/deductions/${id}`, { method: "PUT", data: details });
      setCaseData(await response.json());
      setNotice("Deduction added to this case.");
    });
  }

  function savePaymentDetails(nextReference, nextAmount, fromEvidence = false, transaction) {
    perform(async () => {
      const response = await caseRequest("/reference", {
        method: "PATCH", data: { utr: nextReference.trim(), amount: nextAmount || null, transaction },
      });
      const updated = await response.json();
      setDraft((current) => current === caseData.draft ? updated.draft : current);
      setCaseData(updated);
      setReference(updated.incident.utr);
      setCaseAmount(updated.incident.amount ?? "");
      if (fromEvidence) {
        setConfirmedFile(reviewFile);
        setReviewFile(null);
      } else {
        setNotice("Payment details saved.");
      }
    });
  }

  function uploadFile(event) {
    event.preventDefault();
    if (!upload) return;
    perform(async () => {
      const payload = new FormData();
      payload.append("file", upload);
      const response = await caseRequest("/evidence", { method: "POST", data: payload });
      setCaseData(await response.json());
      setUpload(null);
      if (fileInput.current) fileInput.current.value = "";
      setNotice("Original file saved. Check its scan results under Uploaded files.");
    });
  }

  function downloadFile(path, name) {
    perform(async () => {
      const response = await caseRequest(path);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = name;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }

  function rescan(item) {
    perform(async () => {
      const response = await caseRequest(`/evidence/${item.id}/ocr`, { method: "POST" });
      setCaseData(await response.json());
    });
  }

  const feedback = <>
    {error && <p className="feedback error" role="alert">{t(error)}</p>}
    {notice && <p className="feedback success" role="status">{t(notice.message || notice, notice.values)}</p>}
  </>;
  const visibleCases = accountCases;
  const visibleDraft = caseData?.draft_is_generated && draft === caseData.draft && locale !== "en-IN"
    ? translatedDraft(draft, t) : draft;
  const deductions = caseData?.incident.additional_deductions || [];
  const complaintText = deductions.length ? [
    visibleDraft.replace(t("I encountered a suspicious incident and have not reported a financial loss."),
      t("At first I noticed suspicious activity. I later found the deductions listed below.")),
    t("Additional deductions") + "\n" + deductions.map(formatDeduction).join("\n"),
  ].join("\n\n") : visibleDraft;
  const showUrgentCaseHelp = role === "victim" && ["plan", "complaints", "draft"].includes(view);

  return <>
    <a className="skip" href="#main">{t("Skip to content")}</a>
    <header className="topbar">
      <div className="shell navigation">
        <button className="brand" onClick={() => navigate("home")} aria-label={t("FINTRACE home")}>
          <span className="brand-mark"><Icon name="shield" size={22} /></span> FINTRACE
        </button>
        <nav aria-label={t("Workspace")} className="nav-links">
          <button className="nav-button" disabled={busy} onClick={() => navigate(workspace)}>{t(workspaceLabel)}</button>
          {session ? <button className="nav-button" disabled={busy} onClick={signOut}>{t("Sign out")}</button> :
            <button className="nav-button" disabled={busy} onClick={() => navigate("signin")}>{t("Sign in")}</button>}
          <button className="nav-button" onClick={() => setGuideOpen(true)}>{t("Help")}</button>
          <LanguageSwitch />
        </nav>
      </div>
    </header>
    {guideOpen && <WelcomeGuide onClose={() => setGuideOpen(false)} />}
    <main className="shell main" id="main">
      {screen === "home" && <>
        {feedback}
        <section className="hero">
          <div className="hero-copy">
            <p className="eyebrow">{t("FINANCIAL FRAUD RESPONSE")}</p>
            <h1 ref={title} tabIndex={-1}>{t("Take the next step after fraud.")}</h1>
            <p className="intro">{t("Report UPI, card, loan app, or investment fraud. Get a response plan, prepare a complaint draft, and keep your evidence together.")}</p>
            <div className="actions hero-actions">
              {role === "victim" && <button className="primary" onClick={beginReport}>{t("Report fraud") + " "}<Icon name="arrow" /></button>}
              <button className="secondary" onClick={() => navigate(session ? workspace : "signup")}>
                {t(session ? workspaceLabel : "Create account")}
              </button>
            </div>
            <p className="small help-line"><Icon name="lock" size={16} />{" " + t("Start with what you know. A transaction reference is optional.")}</p>
          </div>
          <section className="preview" aria-label={t("Example response plan")}>
            <div className="preview-top"><span className="icon-box"><Icon name="clock" /></span><span className="sample">{t("EXAMPLE")}</span></div>
            <h2>{t("Your response plan")}</h2>
            <ol className="preview-list">
              {[
                ["Report the payment", "Do now"],
                ["Keep your receipt and messages", "Within 2 hours"],
                ["Review your complaint draft", "Within 24 hours"],
              ].map(([label, timing], index) => <li key={label}><span className="number">{index + 1}</span><div><strong>{t(label)}</strong><span>{t(timing)}</span></div></li>)}
            </ol>
          </section>
        </section>
        <section className="home-notice"><Icon name="shield" /><p><strong>{t("Keep your credentials private.")}</strong>{" " + t("Never enter an OTP, PIN, CVV, or banking password. FINTRACE prepares drafts for you to review and cannot guarantee recovery.")}</p></section>
      </>}

      {["signin", "signup"].includes(screen) && <AuthForm key={screen} title={title} register={screen === "signup"}
        busy={busy} feedback={feedback} onSubmit={submitAuth} onSwitch={() => navigate(screen === "signup" ? "signin" : "signup")} />}
      {screen === "admin" && role === "admin" && <Admin accessToken={session.access_token} api={api} title={title} />}
      {screen === "authority" && authorityWorkspaces[role] && <AuthorityPractice role={role} token={accountToken} api={api} title={title} />}

      {screen === "report" && <div className="centered">
        <p className="eyebrow">{t("FRAUD REPORT")}</p>
        <UrgentReporting />
        <ol className="progress" aria-label={t("Report progress")}>{stepLabels.map((label, index) =>
          <li key={label} aria-current={index === step ? "step" : undefined} className={index <= step ? "active" : ""}>
            <span>{index < step ? <Icon name="check" size={14} /> : index + 1}</span>{t(label)}
          </li>)}
        </ol>
        <section className="card form-card">
          <h1 ref={title} tabIndex={-1}>{t(["What happened?", "Add the payment details", "Review your report"][step])}</h1>
          <form onSubmit={submitReport}>
            {step === 0 && <>
              <label className="type-field">{t("Fraud type") + " "}<select value={report.fraud_type}
                  onChange={(event) => setReport({ ...report, fraud_type: event.target.value })}>
                  {Object.entries(fraudTypes).map(([id, type]) => <option key={id} value={id}>{t(type.label)}</option>)}
                </select>
              </label>
              <FraudTypeSuggestion description={report.description} selectedType={report.fraud_type}
                onDescription={(description) => setReport((current) => ({ ...current, description }))}
                request={async (description) => (await api("/fraud-type/suggest", {
                  method: "POST", token: session?.access_token, data: { description },
                })).json()}
                labelFor={(type) => t(fraudTypes[type].label)}
                onSelect={(fraud_type) => setReport((current) => ({ ...current, fraud_type }))} />
              <p className="muted">{t("Choose the option that best describes the payment.")}</p>
              <fieldset className="choices">
                <legend className="sr-only">{t("How the payment happened")}</legend>
                {outcomes.map(([value, label, detail]) => <label className={report.outcome === value ? "choice selected" : "choice"} key={value}>
                  <input type="radio" name="outcome" value={value} required checked={report.outcome === value}
                    onChange={() => setReport({ ...report, outcome: value, amount: value === "no_loss" ? "" : report.amount })} />
                  <span><strong>{t(label)}</strong><span className="muted">{t(detail)}</span></span>
                </label>)}
              </fieldset>
            </>}
            {step === 1 && <div className="fields">
              <p className="muted">{t("Add the details you have. You can add the transaction reference later.")}</p>
              <div className="two-fields">
                {report.outcome !== "no_loss" && <label>{t("Amount in rupees") + " "}<span className="optional">{t("Optional")}</span>
                  <input type="number" inputMode="decimal" min="0.01" max="100000000" step="0.01" value={report.amount}
                    onChange={(event) => setReport({ ...report, amount: event.target.value })} /></label>}
                <label>{t("Transaction reference (UTR)") + " "}<span className="optional">{t("Optional")}</span>
                  <input value={report.utr} maxLength={32} pattern="[A-Za-z0-9\x2d]*"
                    onChange={(event) => setReport({ ...report, utr: event.target.value })} /></label>
              </div>
              <label>{t("Describe what happened") + " "}<textarea required minLength={10} maxLength={1500} rows={4} aria-describedby="description-hint"
                  placeholder={t(fraudTypes[report.fraud_type].example)}
                  value={report.description} onChange={(event) => setReport({ ...report, description: event.target.value })} />
              </label>
              <p className="small muted" id="description-hint">{t("Leave out OTPs, PINs, CVVs, and passwords.")}</p>
              <NewCaseDeductions items={report.additional_deductions}
                onChange={(items) => setReport((current) => ({ ...current, additional_deductions: items }))} />
            </div>}
            {step === 2 && <>
              <p className="muted">{t("Check these details before creating your case.")}</p>
              <dl className="facts">
                <div><dt>{t("Fraud type")}</dt><dd>{t(fraudTypes[report.fraud_type].label)}</dd></div>
                <div><dt>{t("Incident")}</dt><dd>{t(outcomes.find(([id]) => id === report.outcome)?.[1] || "")}</dd></div>
                <div><dt>{t("Amount")}</dt><dd>{report.amount ? currency.format(Number(report.amount)) : t(report.outcome === "no_loss" ? "No loss reported" : "Not provided")}</dd></div>
                <div><dt>{t("UTR")}</dt><dd>{report.utr || t("Not provided")}</dd></div>
                <div><dt>{t("Description")}</dt><dd>{report.description}</dd></div>
              </dl>
              <DeductionList items={report.additional_deductions} />
            </>}
            {feedback}
            <div className="actions form-actions">
              <button type="button" className="secondary" disabled={busy} onClick={() => step ? (clearFeedback(), setStep(step - 1)) : navigate("home")}>{t("Back")}</button>
              <button className="primary" disabled={busy}>{t(busy ? "Creating…" : step === 2 ? "Create case" : "Continue")} <Icon name="arrow" /></button>
            </div>
          </form>
        </section>
      </div>}

      {screen === "helper" && role === "helper" && <div className="centered tracking-stack">
        <h1 ref={title} tabIndex={-1}>{t("Assigned cases")}</h1>
        <p className="intro">{t("Help people understand their response plan, record assistance notes, and keep track of follow-ups.")}</p>
        {feedback}
        {listBusy ? <p className="muted" role="status">{t("Loading your saved cases…")}</p> : visibleCases.length === 0 ?
          <p className="muted">{t("Cases will appear here when an administrator assigns them to you.")}</p> :
          <SavedCaseList items={visibleCases} busy={busy} onOpen={openCase} />}
      </div>}

      {screen === "saved" && role === "victim" && <div className="centered">
        <p className="eyebrow">{t("WORKSPACE")}</p>
        <h1 ref={title} tabIndex={-1}>{t("Saved cases")}</h1>
        <p className="intro">{session ? t("Signed in as {email}.", { email: session.account.email }) : t("Open a case you created in this browser. Sign in to save cases to an account.")}</p>
        <div className="actions saved-actions">
          <button className="primary" onClick={beginReport}>{t("Report fraud") + " "}<Icon name="arrow" /></button>
          {session && saved.length > 0 && <button className="secondary" disabled={busy || listBusy} onClick={moveCases}>{t("Move browser cases to this account")}</button>}
        </div>
        {feedback}
        {listBusy ? <p className="muted" role="status">{t("Loading your saved cases…")}</p> : visibleCases.length === 0 ? <section className="card empty">
          <span className="icon-box"><Icon name="file" /></span>
          <h2>{t("No cases yet")}</h2><p className="muted">{t("Once you report an incident, you can reopen it here.")}</p>
        </section> : <>
          <CaseInsights cases={visibleCases} />
          <SavedCaseList items={visibleCases} busy={busy} onOpen={openCase} />
        </>}
      </div>}

      {screen === "case" && caseData && <div className="case-layout">
        <section className="case-main">
          <p className="eyebrow">{t("{type} case {id}", { type: t(fraudTypes[caseData.incident.fraud_type].label), id: caseData.id.slice(0, 8).toUpperCase() })}</p>
          <h1 ref={title} tabIndex={-1}>{t(caseViews.find(([id]) => id === view)[1])}</h1>
          <nav aria-label={t("Case sections")} className="case-nav">{visibleViews.map(([id, name]) =>
            <button key={id} aria-current={id === view ? "page" : undefined} disabled={busy} onClick={() => changeView(id)}>{t(name)}</button>)}</nav>
          {showUrgentCaseHelp && <>
            <UrgentReporting>
              <CaseDeductions key={caseId} count={deductions.length} busy={busy} onSave={saveDeduction} />
            </UrgentReporting>
            {feedback}
          </>}
          {view === "complaints" && role === "victim" && <ComplaintChannels key={caseId} request={complaintRequest}
            practiceRequest={session ? practiceRequest : undefined} draft={complaintText}
            noLoss={caseData.incident.outcome === "no_loss" && !deductions.length} />}
          {(view === "activity" || view === "draft") && <DeductionList items={deductions} />}
          {view === "activity" && <CaseTracking key={caseData.id} record={caseData} activity={activity} busy={busy} feedback={feedback} helper={role === "helper"}
            onTracking={saveTracking}
            onFollowUp={(data) => saveActivity("/follow-ups", "POST", data, "Follow-up saved.")}
            onReply={(data) => saveActivity("/replies", "POST", data, "Response logged.")}
            onNote={(data) => saveActivity("/helper-notes", "POST", data, "Assistance note saved.")}
            onComplete={(id, completed) => saveActivity(`/follow-ups/${id}`, "PATCH", { completed }, completed ? "Follow-up completed." : "Follow-up reopened.")} />}
          {view === "plan" && <>
            <p className="muted">{t("For urgent fraud, use the official channels below right away. FINTRACE’s time targets for organizing evidence and reviewing your draft are planning reminders.")}</p>
            {caseData.steps[0] && <ReadAloud key={caseData.id} step={caseData.steps[0]} incident={caseData.incident} suspended={Boolean(stepGuide)} />}
            <ol className="timeline" aria-label={t("Fraud response roadmap")} role="list">{caseData.steps.map((item, index) => {
              const done = caseData.completed_steps.includes(item.id);
              const urgent = item.target === "Do now";
              return <li className={done ? "timeline-stop is-complete" : "timeline-stop"} key={item.id}>
                <span className="road-segment" aria-hidden="true" />
                <span className="road-marker" aria-hidden="true">{done ? <Icon name="check" size={16} /> : index + 1}</span>
                <div className="card timeline-content">
                  <div className="deadline-stamp" data-urgent={urgent}>
                    <span>{t(item.target)}</span>
                    <time dateTime={item.due_at}>{deadline.format(new Date(item.due_at))}</time>
                  </div>
                  <h2><button type="button" className="timeline-guide-trigger" aria-haspopup="dialog"
                    onClick={(event) => { guideTrigger.current = event.currentTarget; setStepGuide({ item, index }); }}>
                    <span>{t(item.title)}</span><Icon name="arrow" size={17} />
                  </button></h2>
                  {item.id === "cybercrime" && <ReportingStepHelp step={item.id} incident={caseData.incident} />}
                  <label className="step-toggle">
                    <input type="checkbox" checked={done} disabled={busy || role === "helper"} onChange={(event) => toggleStep(item.id, event.target.checked)}
                      aria-label={t("Mark {step} complete", { step: t(item.title) })} />
                    <span>{t(done ? "Completed" : "Mark complete")}</span>
                  </label>
                </div>
              </li>;
            })}</ol>
            {stepGuide && <StepGuide {...stepGuide} incident={caseData.incident} canOpenEvidence={caseData.can_view_evidence !== false}
              onClose={closeStepGuide} onOpen={changeView} />}
            <EscalationHelp fraudType={caseData.incident.fraud_type} />
          </>}
          {view === "draft" && <section className="card form-card">
            <p className="muted">{t("Add the incident date, check the payment details, and name the bank, issuer, or organization you’re contacting. You can use the official reporting links under Response plan to file the complaint yourself.")}</p>
            <form onSubmit={saveDraft} className="fields">
              <label>{t("Draft text")}<textarea className="draft-text" rows={12} value={visibleDraft} maxLength={5000} required readOnly={role === "helper"} onChange={(event) => setDraft(event.target.value)} /></label>
              <div className="actions">
                {role !== "helper" && <button className="primary" disabled={busy || draft === caseData.draft}>{t("Save draft")}</button>}
                <button className="secondary" type="button" onClick={() => perform(async () => { await navigator.clipboard.writeText(complaintText); setNotice("Draft copied."); })}>{t("Copy draft")}</button>
              </div>
            </form>
          </section>}
          {view === "evidence" && caseData.can_view_evidence !== false && <>
            {feedback}
            {role !== "helper" && <section className="card form-card evidence-section">
              <h2>{t("Upload evidence")}</h2>
              <p className="muted" id="upload-hint">{t("Add a screenshot, receipt, or statement as a PNG, JPEG, WebP, or PDF up to 5 MB. FINTRACE stores the original encrypted and scans it for payment details.")}</p>
              <form onSubmit={uploadFile} className="fields">
                <div className="evidence-picker">
                  <input id="evidence-file" className="sr-only" ref={fileInput} type="file" accept=".jpg,.jpeg,.png,.webp,.pdf"
                    aria-describedby="upload-hint" required onChange={(event) => setUpload(event.target.files[0] || null)} />
                  <label className="secondary" htmlFor="evidence-file">{t("Choose an evidence file")}</label>
                  {upload && <span className="small" role="status">{upload.name}</span>}
                </div>
                <div className="actions"><button className="primary" disabled={!upload || busy}><Icon name="upload" /> {t(busy && upload ? "Saving and scanning…" : "Save and scan evidence")}</button></div>
              </form>
            </section>}
            <section className="card form-card evidence-section">
              <h2>{t("Uploaded files")}</h2>
              {caseData.evidence.length === 0 ? <p className="muted">{t("Upload a file to see its timestamp, SHA-256 hash, and scan results here.")}</p> :
                <ul className="evidence-list">{caseData.evidence.map((item) => <li key={item.id}>
                  <div className="file-heading"><strong>{item.name}</strong><button className="text-button" disabled={busy} onClick={() => downloadFile(`/evidence/${item.id}`, item.name)}>{t("Download original")}</button></div>
                  <p className="small muted">{t("Uploaded") + " "}<time dateTime={item.uploaded_at}>{dateTime.format(new Date(item.uploaded_at))}</time></p>
                  <p className="small hash"><strong>{t("SHA-256")}</strong> <code>{item.sha256}</code></p>
                  <ScanResult result={item.ocr} noLoss={caseData.incident.outcome === "no_loss"}
                    busy={busy} readOnly={role === "helper"} reviewing={reviewFile === item.id} incident={caseData.incident}
                    onRetry={() => rescan(item)} onReview={() => { setConfirmedFile(null); setReviewFile(item.id); }}
                    onCancel={() => setReviewFile(null)}
                    onConfirm={(utr, amount, transaction) => savePaymentDetails(utr, amount, true, transaction)} />
                  {confirmedFile === item.id && <p className="small evidence-confirmation" role="status">{t("Confirmed payment details saved to this case.")}</p>}
                </li>)}</ul>}
            </section>
            <section className="card form-card evidence-section">
              <h2>{t("Export evidence index")}</h2>
              <p className="muted">{caseData.evidence.length
                ? t(caseData.evidence.length === 1 ? "The PDF lists {count} file with its upload timestamp and SHA-256 hash." : "The PDF lists {count} files with their upload timestamps and SHA-256 hashes.", { count: caseData.evidence.length })
                : t("Upload at least one file to download the evidence index.")}</p>
              <button className="secondary" disabled={!caseData.evidence.length || busy}
                onClick={() => downloadFile("/evidence-index.pdf", `fintrace-evidence-${caseData.id}.pdf`)}>{t("Download index PDF")}</button>
            </section>
            <OcrBenchmark />
          </>}
          {!showUrgentCaseHelp && view !== "evidence" && view !== "activity" && feedback}
        </section>
        <aside className="card case-aside">
          <span className="icon-box"><Icon name="file" /></span>
          <h2>{t("Case details")}</h2>
          <dl className="facts compact">
            <div><dt>{t("Status")}</dt><dd><CaseStatus status={caseData.status} /></dd></div>
            <div><dt>{t("Amount")}</dt><dd>{caseData.incident.amount ? currency.format(Number(caseData.incident.amount)) : t("Not provided")}</dd></div>
            <div><dt>{t("Steps completed")}</dt><dd>{t("{done} of {total}", { done: caseData.completed_steps.length, total: caseData.steps.length })}</dd></div>
          </dl>
          {transactionFields.some(([key]) => caseData.incident.transaction?.[key]) && <details>
            <summary>{t("Confirmed transaction details")}</summary>
            <dl className="facts compact">{transactionFields.map(([key, label]) => caseData.incident.transaction[key] &&
              <div key={key}><dt>{t(label)}</dt><dd>{key === "payment_status" ? t(caseData.incident.transaction[key]) : caseData.incident.transaction[key]}</dd></div>)}</dl>
          </details>}
          {role !== "helper" && <form onSubmit={saveReference} className="fields">
            {caseData.incident.outcome !== "no_loss" && <label>{t("Amount in rupees") + " "}<input type="number" inputMode="decimal" min="0.01" max="100000000" step="0.01" value={caseAmount} placeholder={t("Optional")}
                onChange={(event) => setCaseAmount(event.target.value)} />
            </label>}
            <label>{t("Transaction reference (UTR)") + " "}<input maxLength={32} pattern="[A-Za-z0-9\x2d]*" value={reference} placeholder={t("Optional")}
                onChange={(event) => setReference(event.target.value)} />
            </label>
            <button className="secondary" disabled={busy || (reference === caseData.incident.utr && caseAmount === (caseData.incident.amount ?? ""))}>{t("Save payment details")}</button>
          </form>}
        </aside>
      </div>}
    </main>
    <footer className="shell footer"><span>FINTRACE</span><span>{t("Hackathon prototype · Use fictional data")}</span></footer>
  </>;
}

function SavedCaseList({ items, busy, onOpen }) {
  const { t, dateTime } = useLocale();
  return <ul className="saved-list">{items.map((item) => <li key={item.id} className="card saved-item">
    <div><strong>{t("{type} case {id}", { type: t(fraudTypes[item.fraud_type || "upi"].label), id: item.id.slice(0, 8).toUpperCase() })}</strong>
      <p className="muted small">{dateTime.format(new Date(item.created_at))}</p>
      <p className="small"><CaseStatus status={item.status} /></p>
      {item.status !== "closed" && item.next_follow_up && <p className="muted small">{t("Next follow-up") + " "}<TrackingDate value={item.next_follow_up} /></p>}
    </div>
    <button className="secondary" disabled={busy} onClick={() => onOpen(item)}>{t("Open case") + " "}<Icon name="arrow" /></button>
  </li>)}</ul>;
}

function AuthForm({ title, register, busy, feedback, onSubmit, onSwitch }) {
  const { t } = useLocale();
  function submit(event) {
    event.preventDefault();
    onSubmit(Object.fromEntries(new FormData(event.currentTarget)));
  }

  return <div className="centered auth-page">
    <section className="card form-card">
      <span className="icon-box"><Icon name="lock" /></span>
      <h1 ref={title} tabIndex={-1}>{t(register ? "Create your account" : "Sign in to FINTRACE")}</h1>
      <p className="muted">{t(register ? "Save a case to your account so you can reopen it from another browser." : "Use your Phase 2 account to reopen your saved cases.")}</p>
      <form className="fields" onSubmit={submit}>
        {register && <label>{t("Name")}<input name="name" autoComplete="name" minLength={2} maxLength={100} required /></label>}
        <label>{t("Email")}<input type="email" name="email" autoComplete="email" maxLength={254} required /></label>
        <label>{t("Password")}<input type="password" name="password" autoComplete={register ? "new-password" : "current-password"}
          minLength={register ? 10 : 1} maxLength={128} required aria-describedby={register ? "password-length" : undefined} /></label>
        {register && <p className="small muted" id="password-length">{t("Use at least 10 characters.")}</p>}
        {feedback}
        <button className="primary" type="submit" disabled={busy}>{t(busy ? "Please wait…" : register ? "Create account" : "Sign in")} <Icon name="arrow" /></button>
      </form>
      <p className="small auth-switch">{t(register ? "Already have an account?" : "New to FINTRACE?")}{" "}
        <button className="text-button" disabled={busy} onClick={onSwitch}>{t(register ? "Sign in" : "Create account")}</button>
      </p>
    </section>
  </div>;
}

function OcrBenchmark() {
  const { t, seconds } = useLocale();
  const benchmark = ocrBenchmark;
  return <section className="card form-card evidence-section" aria-labelledby="ocr-benchmark-heading">
    <h2 id="ocr-benchmark-heading">{t("OCR benchmark")}</h2>
    <p className="muted">{t("Measured on {count} synthetic receipts and statements with known answers.", { count: benchmark.documents })}</p>
    <dl className="ocr-metrics">
      <div><dt>{t("Accuracy")}</dt><dd>{benchmark.accuracy_percent}%
        <span className="ocr-match-count">{t("{done} of {total} fields matched", { done: benchmark.correct, total: benchmark.field_count })}</span></dd></div>
      {benchmark.timed_scans > 0 && <>
        <div><dt>{t("Median scan time")}</dt><dd>{seconds.format(benchmark.median_ms / 1000)}{" " + t("s")}</dd></div>
        <div><dt>{t("95th-percentile scan time")}</dt><dd>{seconds.format(benchmark.p95_ms / 1000)}{" " + t("s")}</dd></div>
      </>}
    </dl>
    <dl className="facts compact ocr-breakdown">
      {[["utr", "UTR or reference"], ["amount", "Amount"], ["document_id", "Document or receipt ID"]].map(([field, label]) =>
        <div key={field}><dt>{t(label)}</dt><dd>{t("{done} / {total} matched", { done: benchmark.scores_by_field[field], total: benchmark.documents })}</dd></div>)}
    </dl>
    <p className="small muted ocr-scope">{t("R2 target is 85% exact field matches. Scan times are measured on this test machine. Accuracy on real uploads can vary.")}</p>
  </section>;
}

function ScanResult({ result, noLoss, busy, readOnly, reviewing, incident, onRetry, onReview, onCancel, onConfirm }) {
  const { t, currency, seconds } = useLocale();
  const scanned = result?.status === "complete";
  const fields = scanned ? result.fields || {} : {};
  const { utr, amount } = fields;
  const detectedDetails = transactionFields.filter(([key]) => fields[key]);
  const otherDetails = detectedDetails.filter(([key]) => key !== "document_id" && (key !== "upi_transaction_id" || utr !== fields[key]));
  const hasSuggestions = utr || amount || detectedDetails.length > 0;
  const amountLabel = amount && (fields.amount_needs_currency_review
    ? t("{amount} (check the currency on your receipt)", { amount }) : currency.format(Number(amount)));
  return <div className="scan-result">
    <h3>{t("OCR result")}</h3>
    {scanned ? <>
      <p className="small muted">{t(result.truncated ? "Scanned the first {count} pages" : result.pages_scanned === 1 ? "Scanned {count} page" : "Scanned {count} pages", { count: result.pages_scanned })}
        {Number.isFinite(result.elapsed_ms) && t(" in {time} s", { time: seconds.format(result.elapsed_ms / 1000) })}.
      </p>
      <dl className="facts compact">
        {[["UTR or reference", utr], ["Amount", amountLabel], ["Document or receipt ID", fields.document_id]].map(([label, value]) =>
          <div key={label}><dt>{t(label)}</dt><dd className={value ? undefined : "muted"}>{value || t("Not detected")}</dd></div>)}
      </dl>
      {otherDetails.length > 0 && <details className="scan-extra">
        <summary>{t("Other detected details")}</summary>
        <dl className="facts compact">
          {otherDetails.map(([key, label]) => <div key={key}><dt>{t(label)}</dt><dd>{key === "payment_status" ? t(fields[key]) : fields[key]}</dd></div>)}
        </dl>
      </details>}
    </> : <p className="small muted">{t(result ? "The scan couldn’t finish. Your original file is saved." : "This file hasn’t been scanned yet.")}</p>}
    {!readOnly && (reviewing ? <form className="fields" aria-label={t("Review payment details")}
      onSubmit={(event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        const transaction = Object.fromEntries(transactionFields.map(([key, , type]) =>
          [key, form.get(key) || (type ? null : "")]));
        onConfirm(form.get("utr") || transaction.upi_transaction_id, form.get("amount"), transaction);
      }}>
      <p className="small muted">{t("Current case:") + " "}{incident.utr || t("no reference")} · {incident.amount ? currency.format(Number(incident.amount)) : t("no amount")}.
        {" " + t(hasSuggestions ? "Compare the OCR results with the original and correct them before saving." : "Enter the details you can confirm from the original.")}
      </p>
      <label>{t("Review transaction reference") + " "}<input name="utr" maxLength={32} pattern="[A-Za-z0-9\x2d]*" defaultValue={utr || incident.utr} autoFocus />
      </label>
      {!noLoss && <label>{t("Review amount in rupees") + " "}<input name="amount" type="number" inputMode="decimal" min="0.01" max="100000000" step="0.01"
          defaultValue={amount || incident.amount || ""} />
      </label>}
      <div className="two-fields">{transactionFields.map(([key, label, type]) => <label key={key}>{t(label)}
        <input name={key} type={type || "text"} maxLength={key.endsWith("_id") ? 64 : 100}
          pattern={key.endsWith("_id") ? "[A-Za-z0-9\\x2d]*" : undefined}
          defaultValue={incident.transaction?.[key] || fields[key] || ""} />
      </label>)}</div>
      <div className="actions">
        <button className="primary" disabled={busy}>{t("Confirm payment details")}</button>
        <button className="secondary" type="button" disabled={busy} onClick={onCancel}>{t("Cancel")}</button>
      </div>
    </form> : <div className="actions scan-actions">
      <button className="secondary" disabled={busy} onClick={onReview}>{t(hasSuggestions ? "Review suggestions" : "Enter details manually")}</button>
      <button className="text-button" disabled={busy} onClick={onRetry}>
        {t(scanned ? "Rescan file" : result ? "Retry scan" : "Scan for payment details")}
      </button>
    </div>)}
  </div>;
}

createRoot(document.getElementById("root")).render(<LocaleProvider><App /></LocaleProvider>);

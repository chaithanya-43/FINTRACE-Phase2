import { useLocale } from "./i18n.jsx";
import React from "react";
import { statusLabels, summarizeCases } from "./tracking-summary.js";

export function TrackingDate({ value }) {
  const { calendarDate } = useLocale();
  return <time dateTime={value}>{calendarDate.format(new Date(value))}</time>;
}

export function CaseStatus({ status }) {
  const { t } = useLocale();
  return <span className="case-status" data-status={status}>{t(statusLabels[status])}</span>;
}

function RecurringNames({ title, items }) {
  const { t } = useLocale();
  return <div>
    <h3>{t(title)}</h3>
    {items.length ? <dl className="pattern-counts">{items.map(({ name, count }) =>
      <div key={name}><dt>{name}</dt><dd>{t("{count} cases", { count })}</dd></div>
    )}</dl> : <p className="small muted">{t("None recorded in more than one case.")}</p>}
  </div>;
}

export function CaseInsights({ cases }) {
  const { t } = useLocale();
  const { ages, payees, apps } = summarizeCases(cases);
  return <section className="card form-card case-insights" aria-labelledby="case-insights-title">
    <h2 id="case-insights-title">{t("Case insights")}</h2>
    <h3>{t("Open cases by age")}</h3>
    <p className="small muted">{t("Age counts full days since each case was created.")}</p>
    <dl className="age-counts">{["0–7 days", "8–30 days", "Over 30 days"].map((label, index) =>
      <div key={label}><dt>{t(label)}</dt><dd>{ages[index]}</dd></div>
    )}</dl>
    <div className="tracking-columns">
      <RecurringNames title="Common payees" items={payees} />
      <RecurringNames title="Common apps or platforms" items={apps} />
    </div>
  </section>;
}

export function CaseTracking({ record, activity, busy, feedback, helper, onTracking, onFollowUp, onReply, onNote, onComplete }) {
  const { t } = useLocale();
  const followUps = activity.filter((item) => item.kind === "follow_up");
  const history = activity.filter((item) => item.kind !== "follow_up");

  function submit(event, action, reset = false) {
    event.preventDefault();
    const form = event.currentTarget;
    action(Object.fromEntries(new FormData(form))).then((saved) => { if (saved && reset) form.reset(); });
  }

  return <div className="tracking-stack">
    {feedback}
    {!helper && <section className="card form-card">
      <h2>{t("Case status and details")}</h2>
      <form className="fields" onSubmit={(event) => submit(event, onTracking)}>
        <label>{t("Case status") + " "}<select name="status" defaultValue={record.status}>
            {Object.entries(statusLabels).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
          </select>
        </label>
        <div className="two-fields">
          <label>{t("Payee name (optional)")}<input name="payee" maxLength={100} defaultValue={record.payee} /></label>
          <label>{t("App or platform (optional)")}<input name="app_name" maxLength={100} defaultValue={record.app_name} /></label>
        </div>
        <div><button className="primary" disabled={busy}>{t("Save case details")}</button></div>
      </form>
    </section>}
    <section className="card form-card">
      <h2>{t("Follow-ups")}</h2>
      <form className="fields" onSubmit={(event) => submit(event, onFollowUp, true)}>
        <label>{t("What do you need to follow up on?")}<input name="text" maxLength={1200} required /></label>
        <label>{t("Follow-up due date")}<input type="date" name="due_on" required /></label>
        <div><button className="secondary" disabled={busy}>{t("Add follow-up")}</button></div>
      </form>
      {followUps.length ? <ul className="activity-list">{followUps.map((item) =>
        <li key={item.id}>
          <label className="step-toggle"><input type="checkbox" checked={Boolean(item.completed_at)} disabled={busy}
            onChange={(event) => onComplete(item.id, event.target.checked)} />{item.text}</label>
          <p className="small muted">{t("Due") + " "}<TrackingDate value={item.happened_on} />{item.completed_at && ` · ${t("Completed")}`}</p>
        </li>
      )}</ul> : <p className="small muted activity-empty">{t("No follow-ups yet.")}</p>}
    </section>
    {helper ? <section className="card form-card">
      <h2>{t("Add an assistance note")}</h2>
      <form className="fields" onSubmit={(event) => submit(event, onNote, true)}>
        <label>{t("Assistance note")}<textarea name="text" rows={3} maxLength={1200} required /></label>
        <div><button className="secondary" disabled={busy}>{t("Save note")}</button></div>
      </form>
    </section> : <section className="card form-card">
      <h2>{t("Log a bank or police response")}</h2>
      <form className="fields" onSubmit={(event) => submit(event, onReply, true)}>
        <div className="two-fields">
          <label>{t("Response from")}<select name="source"><option value="bank">{t("Bank")}</option><option value="police">{t("Police")}</option></select></label>
          <label>{t("Date received")}<input type="date" name="received_on" required /></label>
        </div>
        <label>{t("Complaint reference (optional)")}<input name="reference" maxLength={100} /></label>
        <label>{t("Response")}<textarea name="text" rows={3} maxLength={1200} required /></label>
        <div><button className="secondary" disabled={busy}>{t("Save response")}</button></div>
      </form>
    </section>}
    <section className="card form-card">
      <h2>{t("Case history")}</h2>
      {history.length ? <ol className="activity-list">{history.map((item) =>
        <li key={item.id}>
          <p className="small muted">{t({ status: "Status update", bank: "Bank response", police: "Police response", helper_note: "Assistance note" }[item.kind])} · <TrackingDate value={item.happened_on} /></p>
          <p>{["status", "bank", "police"].includes(item.kind) ? t(item.text) : item.text}</p>
          {item.reference && <p className="small muted">{t("Reference") + " "}{item.reference}</p>}
        </li>
      )}</ol> : <p className="small muted">{t("Status changes and dated responses will appear here.")}</p>}
    </section>
  </div>;
}

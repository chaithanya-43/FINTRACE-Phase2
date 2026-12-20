import React, { useEffect, useState } from "react";
import { useLocale } from "./i18n.jsx";

export const channelLabels = { bank: "Bank or payment provider", cybercrime: "Cybercrime police", rbi: "RBI Ombudsman" };
export const responseLabels = { more_information: "More information requested", unresolved: "Still unresolved", resolved: "Resolved" };

const channelDetails = {
  bank: ["Use your bank or payment provider’s official complaint channel. Report the disputed payment and keep its acknowledgement.",
    "Have the payment date, amount, transaction reference and receipt ready."],
  cybercrime: ["For urgent financial cyber fraud, report promptly through 1930 or the national cybercrime portal.",
    "Keep the acknowledgement number so you can check the status later."],
  rbi: ["Use RBI CMS for an eligible complaint about a regulated provider. Start with the complaint you made to that provider.",
    "Keep your bank complaint number, the date it was received, and its reply if you received one."],
};

export function ResponseOptions() {
  const { t } = useLocale();
  return Object.entries(responseLabels).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>);
}

const packetRequests = {
  bank: "Please review the disputed payment and give me a complaint reference and written response.",
  cybercrime: "Please record this incident and provide an acknowledgement so I can track the report.",
  rbi: "Please review my complaint about the provider’s handling of the matter described below.",
};

export default function ComplaintChannels({ request, practiceRequest, draft, noLoss }) {
  const { t, calendarDate } = useLocale();
  const [channel, setChannel] = useState("bank");
  const [records, setRecords] = useState([]);
  const [practice, setPractice] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const current = records.find((record) => record.channel === channel);
  const bank = records.find((record) => record.channel === "bank");
  const exercise = practice.find((item) => item.channel === channel);
  const suspiciousContact = channel === "cybercrime" && noLoss;

  useEffect(() => {
    let active = true;
    request("/complaints").then((rows) => { if (active) setRecords(rows); })
      .catch((failure) => { if (active) setError(failure.message); });
    if (practiceRequest) {
      practiceRequest("").then((rows) => { if (active) setPractice(rows); })
        .catch((failure) => { if (active) setError(failure.message); });
    }
    return () => { active = false; };
  }, [request, practiceRequest]);

  async function run(action, confirmation) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      if (confirmation) setNotice(confirmation);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  function save(event, part) {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    run(async () => {
      const record = await request(`/complaints/${channel}/${part}`, { method: "PUT", data });
      setRecords((items) => [...items.filter((item) => item.channel !== channel), record]);
    }, part === "submission" ? "Complaint acknowledgement saved." : "Complaint reply saved.");
  }

  function updatePractice(start) {
    return run(async () => {
      if (start) await practiceRequest("/" + channel, { method: "POST" });
      setPractice(await practiceRequest(""));
    }, start ? "Fictional practice request created." : undefined);
  }

  function copyPacket() {
    const prior = channel === "rbi" && bank
      ? "\n\n" + t("Earlier bank complaint: {reference} · {date}", {
        reference: bank.reference, date: calendarDate.format(new Date(bank.received_on)),
      }) + (bank.outcome ? "\n" + t(responseLabels[bank.outcome]) : "") : "";
    const packet = [t(channelLabels[channel]), t(packetRequests[channel]), draft + prior].join("\n\n");
    return run(() => navigator.clipboard.writeText(packet), "Complaint copied.");
  }

  return <div className="tracking-stack">
    <nav className="case-nav" aria-label={t("Complaint destinations")}>
      {Object.entries(channelLabels).map(([key, label]) => <button key={key} type="button" aria-pressed={channel === key}
        onClick={() => { setChannel(key); setNotice(""); setError(""); }} disabled={busy}>{t(label)}</button>)}
    </nav>
    {error && <p className="feedback error" role="alert">{t(error)}</p>}
    {notice && <p className="feedback success" role="status">{t(notice)}</p>}
    <section className="card form-card">
      <h2>{t(channelLabels[channel])}</h2>
      <p>{t(suspiciousContact ? "Report a suspicious call, message, or account using the official Report Suspect form." : channelDetails[channel][0])}</p>
      <p className="muted">{t(channelDetails[channel][1])}</p>
      {channel === "rbi" && <p className="small">{bank
        ? t("Bank complaint on record: {reference}", { reference: bank.reference })
        : t("Record your bank complaint acknowledgement first to prepare the RBI packet.")}{" "}
        <a className="source-link" href="https://www.rbi.org.in/Commonman/English/Scripts/FAQs.aspx?Id=3407"
          target="_blank" rel="noreferrer">{t("RBI eligibility and timing")}</a></p>}
      <div className="actions">
        <button className="secondary" disabled={busy || (channel === "rbi" && !bank)} onClick={copyPacket}>{t("Copy complaint packet")}</button>
        {suspiciousContact && <a className="secondary" href="https://cybercrime.gov.in/Webform/cyber_suspect.aspx"
          target="_blank" rel="noreferrer">{t("Open Report Suspect form")}</a>}
        {channel === "cybercrime" && !suspiciousContact && <>
          <a className="secondary" href="tel:1930">{t("Call 1930")}</a>
          <a className="secondary" href="https://cybercrime.gov.in/" target="_blank" rel="noreferrer">{t("Open cybercrime.gov.in")}</a>
        </>}
        {channel === "rbi" && <a className="secondary" href="https://cms.rbi.org.in/" target="_blank" rel="noreferrer">{t("Open RBI CMS")}</a>}
      </div>
    </section>
    <section className="card form-card">
      <h2>{t("Complaint acknowledgement")}</h2>
      <form className="fields" key={channel + (current?.reference || "") + (current?.received_on || "")} onSubmit={(event) => save(event, "submission")}>
        <div className="two-fields">
          <label>{t("Complaint reference")}<input name="reference" maxLength={100} required defaultValue={current?.reference} readOnly={Boolean(current?.outcome)} /></label>
          <label>{t("Date the organization received it")}<input name="received_on" type="date" required defaultValue={current?.received_on} /></label>
        </div>
        <div><button className="secondary" disabled={busy}>{t("Save acknowledgement")}</button></div>
      </form>
    </section>
    {current && <section className="card form-card">
      <h2>{t("Reply and next action")}</h2>
      <p role="status">{t(current.outcome ? responseLabels[current.outcome] : "Awaiting reply")}</p>
      {current.outcome === "more_information" && <p>{t("Gather what was requested and send it through the same official channel.")}</p>}
      {current.outcome === "unresolved" && channel === "bank" && <button className="secondary"
        onClick={() => setChannel("rbi")}>{t("Review RBI escalation")}</button>}
      {current.outcome === "resolved" && <p>{t("Check the actual outcome before closing the case.")}</p>}
      <form className="fields" key={channel + (current.replied_on || "") + (current.outcome || "")} onSubmit={(event) => save(event, "reply")}>
        <div className="two-fields">
          <label>{t("Reply outcome")}<select name="outcome" defaultValue={current.outcome || "more_information"}><ResponseOptions /></select></label>
          <label>{t("Date received")}<input name="received_on" type="date" required min={current.received_on} defaultValue={current.replied_on || ""} /></label>
        </div>
        <div><button className="secondary" disabled={busy}>{t("Save response")}</button></div>
      </form>
    </section>}
    {practiceRequest && <section className="card form-card authority-practice">
      <h2>{t("Fictional practice request")}</h2>
      <p>{t("Practice uses a separate sample. Your case details and files stay private.")}</p>
      {exercise && <p role="status">{t(exercise.outcome ? responseLabels[exercise.outcome] : "Awaiting reply")} · {exercise.id.slice(0, 8).toUpperCase()}</p>}
      <div className="actions">
        {!exercise && <button className="secondary" disabled={busy} onClick={() => updatePractice(true)}>{t("Start practice request")}</button>}
        {exercise && <button className="secondary" disabled={busy} onClick={() => updatePractice(false)}>{t("Check practice reply")}</button>}
      </div>
    </section>}
  </div>;
}

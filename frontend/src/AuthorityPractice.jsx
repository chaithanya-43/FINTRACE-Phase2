import React, { useEffect, useState } from "react";
import { useLocale } from "./i18n.jsx";
import { ResponseOptions, responseLabels } from "./ComplaintChannels.jsx";

export const authorityWorkspaces = {
  bank_demo: { path: "/demo/bank", title: "Bank practice inbox", detail: "Review a fictional disputed payment and choose a bank reply." },
  cybercrime_demo: { path: "/demo/cybercrime", title: "Cybercrime practice inbox", detail: "Review a fictional incident report and choose a police reply." },
  rbi_demo: { path: "/demo/rbi", title: "RBI practice inbox", detail: "Review a fictional escalation after a bank complaint and choose a reply." },
};

const examples = {
  bank_demo: "Sample case: A person disputed a fictional ₹750 UPI payment. Choose a reply about the dispute.",
  cybercrime_demo: "Sample case: A caller impersonated a payment support agent. Choose a reply about the fictional incident.",
  rbi_demo: "Sample case: A provider replied to a fictional complaint, but the dispute remains unresolved. Choose a reply about the escalation.",
};

export default function AuthorityPractice({ role, token, api, title }) {
  const { t, dateTime } = useLocale();
  const workspace = authorityWorkspaces[role];
  const [queue, setQueue] = useState([]);
  const [pending, setPending] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const request = (path, options) => api("/authority-practice" + path, { ...options, token }).then((response) => response.json());

  async function load() {
    setPending(true);
    setError("");
    try { setQueue(await request("")); }
    catch (failure) { setError(failure.message); }
    finally { setPending(false); }
  }

  useEffect(() => {
    let active = true;
    api("/authority-practice", { token }).then((response) => response.json())
      .then((rows) => { if (active) { setQueue(rows); setPending(false); } })
      .catch((failure) => { if (active) { setError(failure.message); setPending(false); } });
    return () => { active = false; };
  }, [api, token]);

  async function reply(event, id) {
    event.preventDefault();
    const outcome = new FormData(event.currentTarget).get("outcome");
    setPending(true);
    setError("");
    setNotice("");
    try {
      const updated = await request(`/${id}/reply`, { method: "PUT", data: { outcome } });
      setQueue((items) => items.map((item) => item.id === updated.id ? updated : item));
      setNotice("Practice reply saved.");
    } catch (failure) {
      setError(failure.message);
    } finally {
      setPending(false);
    }
  }

  return <div className="centered tracking-stack">
    <h1 ref={title} tabIndex={-1}>{t(workspace.title)}</h1>
    <p className="intro">{t(workspace.detail)}</p>
    <button className="secondary" disabled={pending} onClick={load}>{t("Refresh practice inbox")}</button>
    {error && <p className="feedback error" role="alert">{t(error)}</p>}
    {notice && <p className="feedback success" role="status">{t(notice)}</p>}
    {!pending && !queue.length && <p className="muted">{t("No fictional requests yet.")}</p>}
    {queue.map((item) => <section key={item.id} className="card form-card">
      <h2>{t("Practice request")} {item.id.slice(0, 8).toUpperCase()}</h2>
      <p className="small muted">{dateTime.format(new Date(item.created_at))} · {t(item.outcome ? responseLabels[item.outcome] : "Awaiting reply")}</p>
      <p>{t(examples[role])}</p>
      <form className="fields" key={item.outcome || "new"} onSubmit={(event) => reply(event, item.id)}>
        <label>{t("Reply outcome")}<select name="outcome" defaultValue={item.outcome || "more_information"}><ResponseOptions /></select></label>
        <div><button className="primary" disabled={pending}>{t("Save practice reply")}</button></div>
      </form>
    </section>)}
  </div>;
}

import { useLocale } from "./i18n.jsx";
import React, { useEffect, useState } from "react";

const pageSize = 25;

export default function Admin({ accessToken, api, title }) {
  const { t, utcTime } = useLocale();
  const [users, setUsers] = useState([]);
  const [cases, setCases] = useState([]);
  const [audit, setAudit] = useState({ events: [], has_more: false });
  const [offset, setOffset] = useState(0);
  const [filters, setFilters] = useState(() => ({ end: new Date().toISOString() }));
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const request = (path, options) => api(path, { ...options, token: accessToken }).then((response) => response.json());

  useEffect(() => {
    let active = true;
    const load = (path) => api(path, { token: accessToken }).then((response) => response.json());
    Promise.all([load("/admin/users"), load("/admin/cases")]).then(([accounts, records]) => {
      if (active) { setUsers(accounts); setCases(records); }
    }).catch((failure) => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [accessToken, api]);

  useEffect(() => {
    let active = true;
    const query = new URLSearchParams({ ...filters, limit: pageSize, offset });
    api(`/admin/audit?${query}`, { token: accessToken }).then((response) => response.json())
      .then((result) => { if (active) setAudit(result); })
      .catch((failure) => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [accessToken, api, filters, offset]);

  async function save(event, path, method, payload, onSaved) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const record = await request(path, { method, data: payload });
      onSaved(record);
      setNotice("Change saved.");
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  function filter(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const next = { end: new Date().toISOString() };
    for (const key of ["action", "user_id"]) {
      if (form.get(key)?.trim()) next[key] = form.get(key).trim();
    }
    const start = form.get("start");
    const end = form.get("end");
    if (start) next.start = `${start}T00:00:00Z`;
    if (end) next.end = new Date(Date.parse(`${end}T00:00:00Z`) + 86_400_000).toISOString();
    setError("");
    setOffset(0);
    setFilters(next);
  }

  return <div className="tracking-stack">
    <h1 ref={title} tabIndex={-1}>{t("Administration")}</h1>
    {error && <p className="feedback error" role="alert">{t(error)}</p>}
    {notice && <p className="feedback success" role="status">{t(notice)}</p>}
    <section className="card form-card">
      <h2>{t("User roles")}</h2>
      <ul className="activity-list">{users.map((user) => <li key={user.id}>
        <form className="actions" onSubmit={(event) => save(event, `/admin/users/${user.id}/role`, "PATCH",
          { role: new FormData(event.currentTarget).get("role") }, (updated) => {
            setUsers((items) => items.map((item) => item.id === updated.id ? updated : item));
            if (updated.role !== "helper") setCases((items) => items.map((item) => item.helper_id === updated.id
              ? { ...item, helper_id: null, evidence_access: false } : item));
          })}>
          <label>{user.email} <select name="role" defaultValue={user.role}>
            <option value="victim">{t("Victim")}</option><option value="helper">{t("Helper")}</option><option value="admin">{t("Admin")}</option>
            {user.email.endsWith("@fintrace.example.com") && <>
              <option value="bank_demo">{t("bank_demo")}</option>
              <option value="cybercrime_demo">{t("cybercrime_demo")}</option>
              <option value="rbi_demo">{t("rbi_demo")}</option>
            </>}
          </select></label>
          <button className="secondary" disabled={busy}>{t("Save role")}</button>
        </form>
      </li>)}</ul>
    </section>
    <section className="card form-card">
      <h2>{t("Helper assignments")}</h2>
      {cases.length === 0 ? <p className="muted">{t("No account-owned cases yet.")}</p> :
        <ul className="activity-list">{cases.map((item) => <li key={item.id}>
          <form className="fields" key={`${item.id}-${item.helper_id}-${item.evidence_access}`} onSubmit={(event) => {
            const form = new FormData(event.currentTarget);
            save(event, `/admin/cases/${item.id}/helper`, "PUT",
              { helper_id: form.get("helper") || null, evidence_access: form.has("evidence") },
              (result) => setCases((records) => records.map((record) => record.id === item.id ? { ...record, ...result } : record)));
          }}>
            <label>{t("Helper for case") + " "}{item.id.slice(0, 8).toUpperCase()}
              <select name="helper" defaultValue={item.helper_id || ""}>
                <option value="">{t("Unassigned")}</option>
                {users.filter((user) => user.role === "helper").map((user) =>
                  <option key={user.id} value={user.id}>{user.email}</option>)}
              </select>
            </label>
            <label className="step-toggle"><input type="checkbox" name="evidence" defaultChecked={item.evidence_access} />{t("Allow evidence viewing and downloading")}</label>
            <div><button className="secondary" disabled={busy}>{t("Save assignment")}</button></div>
          </form>
        </li>)}</ul>}
    </section>
    <section className="card form-card">
      <h2>{t("Audit log")}</h2>
      <form className="fields" onSubmit={filter}>
        <div className="two-fields">
          <label>{t("Action")}<input name="action" placeholder="evidence_uploaded" pattern="[a-z_]{1,60}" /></label>
          <label>{t("Acting user ID")}<input name="user_id" /></label>
          <label>{t("From (UTC)")}<input name="start" type="date" /></label>
          <label>{t("Through (UTC)")}<input name="end" type="date" /></label>
        </div>
        <div><button className="secondary">{t("Apply filters")}</button></div>
      </form>
      {audit.events.length ? <div className="audit-scroll" role="region" tabIndex={0} aria-label={t("Audit events")}><table className="audit-table">
        <thead><tr>{["Timestamp (UTC)", "User ID", "Role", "Action", "Resource", "Result"].map((label) => <th scope="col" key={label}>{t(label)}</th>)}</tr></thead>
        <tbody>{audit.events.map((event) => <tr key={event.id}>
          <td>{utcTime.format(new Date(event.happened_at))}</td><td>{event.actor_id || t("Anonymous")}</td>
          <td>{t(event.actor_role)}</td><td>{t(event.action)}</td><td>{t(event.resource_type)} {event.resource_id}</td><td>{t(event.result)}</td>
        </tr>)}</tbody>
      </table></div> : <p className="muted">{t("No events match the filters.")}</p>}
      <div className="actions">
        <button className="secondary" disabled={!offset} onClick={() => setOffset(offset - pageSize)}>{t("Previous")}</button>
        <span className="small">{t("Page") + " "}{offset / pageSize + 1}</span>
        <button className="secondary" disabled={!audit.has_more} onClick={() => setOffset(offset + pageSize)}>{t("Next")}</button>
      </div>
    </section>
  </div>;
}

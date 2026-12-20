import React, { useRef } from "react";
import { useLocale } from "./i18n.jsx";

const limit = 20;
const emptyDeduction = { amount: "", transaction_date: "", utr: "" };

function DeductionFields({ value, onChange }) {
  const { t } = useLocale();
  const bind = (name) => value ? {
    value: value[name], onChange: (event) => onChange({ ...value, [name]: event.target.value }),
  } : {};
  return <div className="two-fields">
    <label>{t("Amount in rupees")}
      <input name="amount" type="number" inputMode="decimal" min="0.01" max="100000000" step="0.01" required {...bind("amount")} />
    </label>
    <label>{t("Transaction date")}
      <input name="transaction_date" type="date" required {...bind("transaction_date")} />
    </label>
    <label>{t("Transaction reference (UTR)")} <span className="optional">{t("Optional")}</span>
      <input name="utr" maxLength={32} pattern="[A-Za-z0-9\x2d]*" {...bind("utr")} />
    </label>
  </div>;
}

export function NewCaseDeductions({ items, onChange }) {
  const { t } = useLocale();
  return <section className="deductions fields">
    <h2>{t("Was more money taken?")}</h2>
    <p className="muted">{t("Add each extra debit separately. Include only deductions related to this incident.")}</p>
    {items.map((item, index) => <fieldset key={index} className="deduction-fields fields">
      <legend>{t("Additional deduction {number}", { number: index + 1 })}</legend>
      <DeductionFields value={item} onChange={(updated) => onChange(items.map((entry, position) => position === index ? updated : entry))} />
      <div><button type="button" className="secondary" onClick={() => onChange(items.filter((_, position) => position !== index))}>
        {t("Remove deduction {number}", { number: index + 1 })}
      </button></div>
    </fieldset>)}
    {items.length < limit && <div><button type="button" className="secondary" onClick={() => onChange([...items, emptyDeduction])}>
      {t("Add another deduction")}
    </button></div>}
  </section>;
}

export function useDeductionText() {
  const { t, currency, calendarDate } = useLocale();
  return (item) => t("{amount} on {date} · Reference: {reference}", {
    amount: currency.format(Number(item.amount)),
    date: calendarDate.format(new Date(item.transaction_date)),
    reference: item.utr || t("Not provided"),
  });
}

export function DeductionList({ items }) {
  const { t } = useLocale();
  const format = useDeductionText();
  if (!items.length) return null;
  return <section className="deductions">
    <h2>{t("Additional deductions")}</h2>
    <ul>{items.map((item, index) => <li key={item.id || index}>{format(item)}</li>)}</ul>
  </section>;
}

export function CaseDeductions({ count, onSave, busy }) {
  const { t } = useLocale();
  const id = useRef(null);
  if (count >= limit) return <p>{t("This case already has 20 additional deductions.")}</p>;
  return <details className="deductions">
    <summary>{t("Report another deduction")}</summary>
    <p>{t("Add this debit to the same FINTRACE case. If you already filed a complaint, contact the bank or reporting channel with its reference and the new debit details.")}</p>
    <form className="fields" onSubmit={async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      id.current ||= crypto.randomUUID();
      if (await onSave(id.current, Object.fromEntries(new FormData(form)))) {
        form.reset();
        id.current = null;
      }
    }}>
      <DeductionFields />
      <div><button className="primary" disabled={busy}>{t("Save deduction to this case")}</button></div>
    </form>
  </details>;
}

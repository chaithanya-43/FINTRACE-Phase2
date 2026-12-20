import React, { useState } from "react";
import { useLocale } from "./i18n.jsx";

export default function FraudTypeSuggestion({ description, selectedType, onDescription, request, labelFor, onSelect }) {
  const { t, locale } = useLocale();
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [confirmed, setConfirmed] = useState(false);

  async function getSuggestion() {
    setError("");
    setResult(null);
    setConfirmed(false);
    setLoading(true);
    try {
      setResult(await request(description.trim()));
    } catch (failure) {
      setError(failure.message);
    } finally {
      setLoading(false);
    }
  }

  const benchmark = result?.benchmark;
  const scores = benchmark?.suggestions;
  const shown = scores && scores.known_suggested + scores.unknown_total - scores.unknown_abstained;
  const isSelected = confirmed && selectedType === result?.fraud_type;
  return <details className="fraud-suggestion">
    <summary>{t("Not sure which fraud type to choose?")}</summary>
    <div className="fields">
      <label>{t("Describe what happened")}<textarea value={description} rows={3} maxLength={1500} disabled={loading}
        aria-describedby="suggestion-hint" onChange={(event) => {
          onDescription(event.target.value);
          setResult(null);
          setError("");
          setConfirmed(false);
        }} /></label>
      <p className="small muted" id="suggestion-hint">{t("Write at least 10 characters in English for a suggestion. Leave out passwords, PINs, and account numbers.")}</p>
      <div><button type="button" className="secondary" disabled={loading || description.trim().length < 10} onClick={getSuggestion}>
        {t(loading ? "Checking description…" : "Suggest fraud type")}
      </button></div>
      {error && <p className="feedback error" role="alert">{t(error)}</p>}
      {result && <>
        <p role="status">{result.fraud_type
          ? t(isSelected ? "Selected type: {type}" : "Suggested type: {type}", { type: labelFor(result.fraud_type) })
          : t(result.reason === "language" ? "Suggestions currently use English descriptions. Choose the fraud type manually."
            : "There is not enough information to suggest a type. Choose the type that fits best.")}</p>
        {result.fraud_type && !isSelected && <div><button type="button" className="secondary" onClick={() => {
          onSelect(result.fraud_type);
          setConfirmed(true);
        }}>{t("Use this type")}</button></div>}
      </>}
      {benchmark && <details className="fraud-benchmark">
        <summary>{t("Fraud type benchmark")}</summary>
        <dl className="facts compact">
          <div><dt>{t("Synthetic test accuracy")}</dt><dd>{new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 1 }).format(benchmark.accuracy)}
            {` (${benchmark.correct_top1}/${benchmark.known_test_records})`}</dd></div>
          <div><dt>{t("Correct suggestions shown")}</dt><dd>{scores.correct_suggestions}/{shown}</dd></div>
          <div><dt>{t("Ambiguous reports left for user review")}</dt><dd>{scores.unknown_abstained}/{scores.unknown_total}</dd></div>
        </dl>
      </details>}
    </div>
  </details>;
}

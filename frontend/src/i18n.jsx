import React, { createContext, useContext, useEffect, useMemo, useState } from "react";
import ui from "./locales/ui.tsv?raw";
import workflow from "./locales/workflow.tsv?raw";
import guidance from "./locales/guidance.tsv?raw";

const preference = "fintrace.phase2.language";
const languages = { "en-IN": "English", "te-IN": "తెలుగు", "hi-IN": "हिन्दी" };
const catalog = new Map([ui, workflow, guidance].flatMap((file) => file.trim().split(/\r?\n/)).map((line) => {
  const [english, telugu, hindi] = line.split("\t");
  return [english, { "te-IN": telugu, "hi-IN": hindi }];
}));
const Locale = createContext(null);

function preferredLanguage() {
  try {
    const saved = localStorage.getItem(preference);
    if (Object.hasOwn(languages, saved)) return saved;
  } catch {
    // The language switch also works when browser storage is disabled.
  }
  return "en-IN";
}

export function LocaleProvider({ children }) {
  const [locale, setLocale] = useState(preferredLanguage);
  useEffect(() => {
    document.documentElement.lang = locale;
    document.title = `FINTRACE · ${catalog.get("FINANCIAL FRAUD RESPONSE")?.[locale] || "Fraud response"}`;
    try { localStorage.setItem(preference, locale); } catch { /* Session-only preference. */ }
  }, [locale]);

  const value = useMemo(() => ({
    locale, setLocale,
    t: (message = "", values = {}) => (catalog.get(message)?.[locale] || message)
      .replace(/\{([a-z]+)\}/g, (match, key) => values[key] ?? match),
    calendarDate: new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" }),
    dateTime: new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }),
    utcTime: new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "medium", timeZone: "UTC" }),
    deadline: new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" }),
    currency: new Intl.NumberFormat(locale, { style: "currency", currency: "INR" }),
    seconds: new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }),
  }), [locale]);

  return <Locale.Provider value={value}>{children}</Locale.Provider>;
}

export function useLocale() {
  return useContext(Locale);
}

export function LanguageSwitch() {
  const { t, locale, setLocale } = useLocale();
  return <select className="language-switch" aria-label={t("Language")} value={locale}
    onChange={(event) => setLocale(event.target.value)}>
    {Object.entries(languages).map(([id, name]) => <option key={id} value={id} lang={id}>{name}</option>)}
  </select>;
}

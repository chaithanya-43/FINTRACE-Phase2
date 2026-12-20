import React, { useEffect, useRef } from "react";
import { GuideAudio } from "./Accessibility.jsx";
import { useLocale } from "./i18n.jsx";
import { ReportingStepHelp } from "./Reporting.jsx";
import guideText from "./locales/step-guides.tsv?raw";

const guides = new Map();
for (const line of guideText.trim().split(/\r?\n/)) {
  const [id, english, telugu, hindi] = line.split("\t");
  if (!guides.has(id)) guides.set(id, []);
  guides.get(id).push({ "en-IN": english, "te-IN": telugu, "hi-IN": hindi });
}

export default function StepGuide({ item, index, incident, canOpenEvidence, onClose, onOpen }) {
  const { t, locale, deadline } = useLocale();
  const dialog = useRef(null);
  const heading = useRef(null);
  const kind = item.id === "cybercrime" && incident.outcome === "no_loss" ? "suspicious" : item.id;
  const instructions = guides.get(kind).map((line) => line[locale]);

  useEffect(() => {
    const modal = dialog.current;
    modal.showModal();
    heading.current?.focus({ preventScroll: true });
    return () => { if (modal.open) modal.close(); };
  }, []);

  return <dialog className="step-guide-dialog" ref={dialog} aria-labelledby="step-guide-title"
    onCancel={(event) => { event.preventDefault(); onClose(); }}>
    <div className="step-guide-header">
      <div className="deadline-stamp" data-urgent={item.target === "Do now"}>
        <span>{t(item.target)}</span><time dateTime={item.due_at}>{deadline.format(new Date(item.due_at))}</time>
      </div>
      <button type="button" className="text-button" onClick={onClose}>{t("Close guide")}</button>
    </div>
    <h2 id="step-guide-title" ref={heading} tabIndex={-1}>{t("Step {step}", { step: index + 1 })} · {t(item.title)}</h2>
    <GuideAudio transcript={instructions.join(" ")} audioPath={`/audio/step-guides/${locale}-${kind}.mp3`} wholeStep />
    <ol className="step-instructions">
      {instructions.map((instruction) => <li key={instruction}>{instruction}</li>)}
    </ol>
    <p className="muted">{t(item.detail)}</p>
    <ReportingStepHelp step={item.id} incident={incident} />
    {item.id === "evidence" && canOpenEvidence && <button type="button" className="primary" onClick={() => onOpen("evidence")}>
      {t("Open evidence vault")}
    </button>}
    {item.id === "complaint" && <button type="button" className="primary" onClick={() => onOpen("draft")}>
      {t("Open complaint draft")}
    </button>}
  </dialog>;
}

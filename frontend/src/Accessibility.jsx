import React, { useEffect, useRef, useState } from "react";
import { LanguageSwitch, useLocale } from "./i18n.jsx";
import spokenActionsSource from "./locales/spoken-actions.tsv?raw";

const guidePreference = "fintrace.phase2.guide.v1";
const spokenActions = new Map(spokenActionsSource.trim().split(/\r?\n/).map((line) => {
  const [key, english, telugu, hindi] = line.split("\t");
  return [key, { "en-IN": english, "te-IN": telugu, "hi-IN": hindi }];
}));
const guideSteps = [
  ["Report fraud", "Choose the fraud type and tell us what happened."],
  ["Response plan", "Open your response plan and listen to the first action."],
  ["Save your evidence and review the draft", "Upload a receipt or statement, check the scan, and edit your complaint draft."],
  ["Track follow-ups", "Save replies and follow-up dates until the case is closed."],
];

export function hasSeenGuide() {
  try { return localStorage.getItem(guidePreference) === "seen"; } catch { return false; }
}

export function WelcomeGuide({ onClose }) {
  const { t } = useLocale();
  const [step, setStep] = useState(0);
  const dialog = useRef(null);
  const heading = useRef(null);
  const finalStep = step === guideSteps.length - 1;

  useEffect(() => {
    const modal = dialog.current;
    modal.showModal();
    return () => { if (modal.open) modal.close(); };
  }, []);
  useEffect(() => { heading.current?.focus(); }, [step]);

  function dismiss() {
    try { localStorage.setItem(guidePreference, "seen"); } catch { /* Session-only dismissal. */ }
    onClose();
  }

  return <dialog className="welcome-dialog" ref={dialog} onCancel={(event) => { event.preventDefault(); dismiss(); }}
    aria-labelledby="welcome-title">
    <div className="welcome-tools">
      <p className="small muted">{t("Welcome to FINTRACE")} · {t("Step {step} of {total}", { step: step + 1, total: guideSteps.length })}</p>
      <LanguageSwitch />
    </div>
    <h2 id="welcome-title" ref={heading} tabIndex={-1}>{t(guideSteps[step][0])}</h2>
    <p>{t(guideSteps[step][1])}</p>
    <div className="actions">
      {step > 0 && <button className="secondary" onClick={() => setStep(step - 1)}>{t("Back")}</button>}
      <button className="primary" onClick={() => finalStep ? dismiss() : setStep(step + 1)}>{t(finalStep ? "Finish" : "Next")}</button>
      <button className="text-button" onClick={dismiss}>{t("Skip guide")}</button>
    </div>
  </dialog>;
}

export function ReadAloud({ step, incident, suspended }) {
  const { t, locale } = useLocale();
  const action = `${incident.fraud_type}-${incident.outcome}`;
  const transcript = spokenActions.get(action)?.[locale] || `${t(step.target)}. ${t(step.title)}.`;
  return <GuideAudio transcript={transcript} audioPath={`/audio/first-action/${locale}-${action}.mp3?v=2`} suspended={suspended} />;
}

export function GuideAudio({ transcript, audioPath, wholeStep = false, suspended = false }) {
  const { t, locale } = useLocale();
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState(false);
  const playback = useRef(null);

  useEffect(() => {
    setPlaying(false);
    setError(false);
    return () => playback.current?.stop();
  }, [audioPath, locale, transcript, suspended]);

  function play(slow = false) {
    playback.current?.stop();
    setError(false);
    setPlaying(true);
    const active = { stop: () => { playback.current = null; } };
    playback.current = active;
    const finish = (failed = false) => {
      if (playback.current !== active) return;
      playback.current = null;
      setPlaying(false);
      setError(failed);
    };
    let triedNative = false;
    const fallback = () => {
      if (playback.current !== active || triedNative) return;
      triedNative = true;
      const synthesizer = window.speechSynthesis;
      const voices = synthesizer?.getVoices()?.filter((voice) => voice.localService) || [];
      const language = locale.slice(0, 2);
      const voice = voices.find((item) => item.lang.toLowerCase() === locale.toLowerCase())
        || voices.find((item) => item.lang.toLowerCase().split(/[-_]/)[0] === language);
      if (!voice || typeof SpeechSynthesisUtterance === "undefined") return finish(true);
      const speech = new SpeechSynthesisUtterance(transcript);
      speech.voice = voice;
      speech.lang = locale;
      speech.rate = slow ? .75 : .9;
      active.stop = () => { playback.current = null; synthesizer.cancel(); };
      speech.onend = () => finish();
      speech.onerror = () => finish(true);
      synthesizer.speak(speech);
    };

    const clip = new Audio(audioPath);
    clip.playbackRate = slow ? .8 : 1;
    clip.preservesPitch = true;
    active.stop = () => { playback.current = null; clip.pause(); };
    clip.onended = () => finish();
    clip.onerror = fallback;
    clip.play().catch(fallback);
  }

  return <div className="read-aloud">
    <div className="actions">
      <button className="secondary" onClick={playing ? () => { playback.current?.stop(); setPlaying(false); } : () => play()}>
        {t(playing ? "Stop audio" : wholeStep ? "Listen to this step" : "Listen to the first action")}
      </button>
      <button className="text-button" disabled={playing} onClick={() => play(true)}>{t("Listen slowly")}</button>
    </div>
    {!wholeStep && <details><summary>{t("Read the spoken instruction")}</summary><p>{transcript}</p></details>}
    {error && <p className="small muted" role="status">{t(wholeStep
      ? "Audio could not play. The steps are written below." : "Audio could not play. The first action is shown below.")}</p>}
  </div>;
}

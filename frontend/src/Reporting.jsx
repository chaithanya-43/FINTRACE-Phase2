import { useLocale } from "./i18n.jsx";
import React from "react";

const cybercrimePortal = "https://www.cybercrime.gov.in/";
const suspectPortal = "https://cybercrime.gov.in/Webform/cyber_suspect.aspx";
const ombudsmanGuide = "https://rbi.org.in/commonman/English/Scripts/FAQs.aspx?Id=3407";
const unauthorizedGuide = "https://www.rbi.org.in/scripts/FS_Notification.aspx?Id=11040&Mode=0&fn=2";
const upiGuide = "https://www.npci.org.in/product/myupi.html";
const lendingGuide = "https://www.rbi.org.in/scripts/FS_Notification.aspx?Id=12848";
const scoresGuide = "https://scores.sebi.gov.in/faqs";

function OfficialLink({ href, children, action = false }) {
  const website = href.startsWith("https:");
  return <a href={href} className={action ? "secondary reporting-action" : "source-link"}
    target={website ? "_blank" : undefined} rel={website ? "noreferrer" : undefined}>{children}</a>;
}

function CybercrimeActions({ noLoss = false }) {
  const { t } = useLocale();
  if (noLoss) {
    return <OfficialLink href={suspectPortal} action>{t("Report a suspicious number or link")}</OfficialLink>;
  }
  return <div className="actions reporting-actions">
    <OfficialLink href="tel:1930" action>{t("Call 1930")}</OfficialLink>
    <OfficialLink href={cybercrimePortal} action>{t("Open cybercrime.gov.in")}</OfficialLink>
  </div>;
}

export function UrgentReporting({ children }) {
  const { t } = useLocale();
  return <aside className="urgent-reporting" aria-labelledby="urgent-reporting-title">
    <h2 id="urgent-reporting-title">{t("Has money been taken?")}</h2>
    <p>{t("Contact your bank or card issuer now using its official app, website, or the number on your card. Report financial cyber fraud to") + " "}<strong>1930</strong>{" " + t("or on the national portal. You can do this before filling in this form.")}</p>
    <CybercrimeActions />
    <details className="deductions">
      <summary>{t("How to block my account or payments")}</summary>
      <ol>
        <li>{t("Open your bank’s official app or website, call the number on your card or statement, or visit a branch.")}</li>
        <li>{t("Say: I suspect fraud. Please secure my account now and block the affected card, UPI or online banking access as appropriate.")}</li>
        <li>{t("Ask what was blocked and keep the bank’s complaint reference. Never tell anyone your OTP, PIN, CVV or password.")}</li>
      </ol>
      <OfficialLink href={unauthorizedGuide}>{t("RBI guidance on unauthorized transactions")}</OfficialLink>
    </details>
    {children}
  </aside>;
}

export function ReportingStepHelp({ step, incident }) {
  const { t } = useLocale();
  if (step === "cybercrime") {
    return <div className="reporting-step-help">
      <CybercrimeActions noLoss={incident.outcome === "no_loss"} />
    </div>;
  }
  if (step === "contact") {
    return <div className="reporting-step-help">
      <p className="small muted"><strong>{t("Have ready:")}</strong>{" " + t("the date, amount, transaction reference if known, and any receipt or statement.")}</p>
      {incident.outcome === "unrecognized" && <OfficialLink href={unauthorizedGuide}>{t("RBI guidance on unauthorized transactions")}</OfficialLink>}
      {incident.fraud_type === "upi" && <OfficialLink href={upiGuide}>{t("NPCI guide to UPI complaints")}</OfficialLink>}
    </div>;
  }
  return null;
}

export function EscalationHelp({ fraudType }) {
  const { t } = useLocale();
  return <details className="card escalation-help">
    <summary>{t("If your complaint is unresolved")}</summary>
    {fraudType === "loan_app" && <div>
      <h3>{t("Complaint about a regulated lender")}</h3>
      <p>{t("Complain to the bank or NBFC behind the loan first. Look for its grievance officer on the lender’s official website or in the app. Keep the complaint and any reply.")}</p>
      <OfficialLink href={lendingGuide}>{t("RBI Digital Lending Directions")}</OfficialLink>
    </div>}
    {fraudType === "investment" && <div>
      <h3>{t("Complaint about a listed company or SEBI-registered intermediary")}</h3>
      <p>{t("Raise the complaint with the company or intermediary first. If it stays unresolved, check whether it qualifies for SEBI SCORES. Use 1930 or the national cybercrime portal promptly for suspected cyber fraud.")}</p>
      <div className="actions"><OfficialLink href="https://scores.sebi.gov.in/" action>{t("Open SEBI SCORES")}</OfficialLink>
        <OfficialLink href={scoresGuide}>{t("SCORES eligibility")}</OfficialLink></div>
    </div>}
    <div>
      <h3>{t("RBI Ombudsman for eligible banking or lender complaints")}</h3>
      <p>{t("Complain to the covered bank, lender, or payment provider first and keep proof. You can check RBI CMS if you’re unhappy with its response, or if you haven’t heard back after the applicable response period. RBI’s FAQ explains when the 30-day period or a longer rule applies.")}</p>
      <div className="actions">
        <OfficialLink href="https://cms.rbi.org.in/" action>{t("Open RBI CMS")}</OfficialLink>
        <OfficialLink href="tel:14448" action>{t("RBI help: 14448")}</OfficialLink>
        <OfficialLink href={ombudsmanGuide}>{t("RBI eligibility and timing")}</OfficialLink>
      </div>
    </div>
  </details>;
}

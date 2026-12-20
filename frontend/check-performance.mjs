import { existsSync, readFileSync } from "node:fs";
import { mkdir, writeFile } from "node:fs/promises";
import { performance } from "node:perf_hooks";
import puppeteer from "../.local/performance-tools/node_modules/puppeteer-core/lib/puppeteer/puppeteer-core.js";

const { url, samples, victim, admin, caseCode } = JSON.parse(readFileSync(0, "utf8"));
const executablePath = process.env.FINTRACE_CHROME || [
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
].find(existsSync);
if (!executablePath) throw new Error("Set FINTRACE_CHROME to the path of an installed Chrome or Edge browser.");

const browser = await puppeteer.launch({ executablePath, headless: true, defaultViewport: { width: 1365, height: 900 } });
const page = (await browser.pages())[0];
const thresholdMs = 2000;
const readyTimeout = 7000;
const results = [];
await page.setCacheEnabled(false);

async function ready(title, content) {
  await page.waitForFunction((heading, selector) => {
    const item = document.querySelector(selector);
    return document.querySelector("main h1")?.textContent.trim() === heading && item?.getClientRects().length > 0;
  }, { timeout: readyTimeout }, title, content);
}

async function click(label, scope = "body") {
  const button = await page.waitForFunction((name, root) => [...document.querySelectorAll(root + " button")]
    .find((item) => item.textContent.trim() === name && !item.disabled), { timeout: readyTimeout }, label, scope);
  await button.asElement().click();
  await button.dispose();
}

async function navigate(path) {
  const response = await page.goto(url + path, { waitUntil: "domcontentloaded", timeout: readyTimeout });
  if (!response?.ok()) throw new Error("Main document returned an unsuccessful response.");
}

async function session(value) {
  await navigate("/");
  await page.evaluate((record) => {
    localStorage.setItem("fintrace.phase2.guide.v1", "seen");
    localStorage.setItem("fintrace.phase2.language", "en-IN");
    if (record) localStorage.setItem("fintrace.phase2.session", JSON.stringify(record));
    else localStorage.removeItem("fintrace.phase2.session");
  }, value);
}

async function saved() {
  await navigate("/");
  await click("Saved cases", "header");
  await ready("Saved cases", ".saved-list .saved-item");
}

async function openCase() {
  const button = await page.waitForFunction((code) => [...document.querySelectorAll(".saved-item")]
    .find((item) => item.textContent.includes(code))?.querySelector("button"), { timeout: readyTimeout }, caseCode);
  await button.asElement().click();
  await button.dispose();
  await ready("Response plan", ".timeline .timeline-stop:nth-child(4)");
}

async function measure(name, setup, action, title, selector) {
  const successful = [];
  const failures = [];
  for (let i = 0; i < samples; i++) {
    try {
      if (setup) await setup();
      const started = performance.now();
      await action();
      await ready(title, selector);
      successful.push(performance.now() - started);
    } catch (error) {
      failures.push({ attempt: i + 1, message: error.message });
    }
  }
  successful.sort((a, b) => a - b);
  const count = successful.length;
  const middle = Math.floor(count / 2);
  const median = count % 2 ? successful[middle] : (successful[middle - 1] + successful[middle]) / 2;
  const rounded = (value) => count ? Number(value.toFixed(1)) : null;
  results.push({
    page: name, samples, successful_samples: count, failed_navigations: failures.length, failures,
    average_ms: rounded(successful.reduce((sum, ms) => sum + ms, 0) / count),
    median_ms: rounded(median), p95_ms: rounded(successful[Math.ceil(count * .95) - 1]),
    max_ms: rounded(successful.at(-1)),
  });
}

try {
  await session(null);
  await measure("Login", null, () => navigate("/login"), "Sign in to FINTRACE", "main input[name=password]");
  await measure("Registration", null, () => navigate("/signup"), "Create your account", "main input[name=name]");
  await measure("Home", null, () => navigate("/"), "Take the next step after fraud.", ".hero .primary");
  await session(victim);
  await measure("Saved cases and analytics", () => navigate("/"), () => click("Saved cases", "header"),
    "Saved cases", ".case-insights .pattern-counts");
  await measure("Case creation form", () => navigate("/"), () => click("Report fraud", "main"),
    "What happened?", "main input[name=outcome]");
  await measure("Case details", saved, openCase, "Response plan", ".timeline .timeline-stop:nth-child(4)");
  const populated = async () => { await saved(); await openCase(); };
  await measure("Evidence vault", populated, () => click("Evidence vault", ".case-nav"),
    "Evidence vault", ".evidence-list .scan-result dl");
  await measure("Complaint draft", populated, () => click("Complaint draft", ".case-nav"), "Complaint draft", ".draft-text");
  await measure("Case activity", populated, () => click("Activity", ".case-nav"), "Activity", "main .activity-list");
  await session(admin);
  await measure("Admin dashboard", null, () => navigate("/admin"), "Administration", ".audit-table tbody tr");
  const report = {
    acceptance: "P95 page-ready time <2000 ms with zero failed navigations",
    timer: "Browser navigation or workspace action until visible main heading and view-specific content",
    browser: await browser.version(), cache_disabled: true, viewport: "1365x900",
    fixture: "12 synthetic cases, 3 recurring payees, 1 uploaded receipt, 2 accounts",
    pages: results,
  };
  await mkdir(".local/nfr", { recursive: true });
  await writeFile(".local/nfr/performance.json", JSON.stringify(report, null, 2) + "\n");
  console.table(results.map(({ failures, ...item }) => item));
  if (results.some((item) => item.failed_navigations || item.p95_ms === null || item.p95_ms >= thresholdMs)) process.exitCode = 1;
} finally {
  await browser.close();
}

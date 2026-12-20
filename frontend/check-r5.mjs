import assert from "node:assert/strict";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";

const { default: puppeteer } = await import("../.local/r5-tools/node_modules/puppeteer-core/lib/puppeteer/puppeteer-core.js");
const { startFlow } = await import("../.local/r5-tools/node_modules/lighthouse/core/index.js");
const root = new URL("./src/locales/", import.meta.url);
const catalog = new Map();
for (const name of ["ui", "workflow", "guidance"]) {
  const content = await readFile(new URL(name + ".tsv", root), "utf8");
  for (const line of content.trimEnd().split(/\r?\n/)) {
    const [key, te, hi, extra] = line.split("\t");
    assert.ok(key && te?.trim() && hi?.trim() && extra === undefined, "Invalid translation row: " + key);
    assert.equal(catalog.has(key), false, "Duplicate translation key: " + key);
    const tokens = (value) => (value.match(/\{[a-z]+\}/g) || []).sort();
    assert.deepEqual(tokens(te), tokens(key), "Telugu interpolation for " + key);
    assert.deepEqual(tokens(hi), tokens(key), "Hindi interpolation for " + key);
    catalog.set(key, { "te-IN": te, "hi-IN": hi });
  }
}
const browser = await puppeteer.launch({
  executablePath: process.env.FINTRACE_CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true, defaultViewport: { width: 360, height: 820, isMobile: true, deviceScaleFactor: 1 },
});
const page = (await browser.pages())[0];
const flow = await startFlow(page, { name: "FINTRACE R5 at phone width", flags: { onlyCategories: ["accessibility"] } });
const origin = process.env.FINTRACE_TEST_WEB || "http://127.0.0.1:5181";
const out = resolve(".local/r5-verification");
const recentDate = (daysAgo) => new Date(Date.now() - daysAgo * 86400000).toISOString().slice(0, 10);
let locale = "en-IN";
const t = (key) => catalog.get(key)?.[locale] || key;
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
await page.evaluateOnNewDocument(() => {
  const NativeAudio = window.Audio;
  window.Audio = function (...args) {
    const audio = new NativeAudio(...args);
    window.fintraceLastAudio = audio;
    return audio;
  };
  if (window.speechSynthesis) window.speechSynthesis.getVoices = () => [];
});

async function ready(screen) {
  await page.waitForFunction((label) => document.querySelector("main h1")?.textContent.trim() === label, {}, t(screen));
}
async function click(label, area = "body") {
  const handle = await page.waitForFunction((text, scope) => [...document.querySelectorAll(scope + " button")]
    .find((button) => button.textContent.trim() === text && !button.disabled), {}, t(label), area);
  await handle.asElement().click();
  await handle.dispose();
}
async function language(next, area = "header") {
  await page.select(area + " .language-switch", next);
  locale = next;
  await page.waitForFunction((lang) => document.documentElement.lang === lang, {}, next);
}
async function viewport(name) {
  const layout = await page.evaluate(() => ({
    width: document.documentElement.clientWidth,
    scroll: document.documentElement.scrollWidth,
    overflowing: [...document.querySelectorAll("main *")]
      .filter((element) => element.getBoundingClientRect().right > document.documentElement.clientWidth + 1)
      .map((element) => element.tagName + "." + element.className).slice(0, 12),
  }));
  assert.equal(layout.width, 360, name + " viewport width");
  assert.equal(layout.scroll, 360, name + " horizontal overflow: " + layout.overflowing.join(", "));
}
async function audit(name) {
  await viewport(name);
  await flow.snapshot({ name });
}

try {
  await mkdir(out, { recursive: true });
  await page.goto(origin, { waitUntil: "networkidle0" });
  await page.waitForSelector("dialog[open]");
  await language("te-IN", "dialog");
  await audit("Telugu first-run guide");
  await click("Next", "dialog");
  assert.equal(await page.$eval("dialog h2", (heading) => heading.textContent), t("Response plan"));
  await click("Skip guide", "dialog");
  await page.reload({ waitUntil: "networkidle0" });
  await ready("Take the next step after fraud.");
  assert.equal(await page.$("dialog[open]"), null, "First-run guide reappeared after dismissing it");
  await audit("Telugu home");
  await click("Report fraud", "main");
  await ready("What happened?");
  await audit("Telugu questionnaire");
  const description = "Someone sent me a fake refund request and I approved it in my payment app.";
  await page.select(".type-field select", "card");
  await page.click(".fraud-suggestion > summary");
  await page.type(".fraud-suggestion textarea", description);
  await click("Suggest fraud type", ".fraud-suggestion");
  await page.waitForFunction(() => document.querySelector(".fraud-suggestion [role=status]")?.textContent.includes("UPI"));
  assert.equal(await page.$eval(".type-field select", (select) => select.value), "card");
  await click("Use this type", ".fraud-suggestion");
  assert.equal(await page.$eval(".type-field select", (select) => select.value), "upi");
  await page.click(".fraud-benchmark > summary");
  assert.match(await page.$eval(".fraud-benchmark .facts", (facts) => facts.textContent), /81\/89/);
  await audit("Telugu fraud-type benchmark");
  await page.click('input[value="approved"]');
  await click("Continue", "main");
  await ready("Add the payment details");
  await language("hi-IN");
  await ready("Add the payment details");
  assert.equal(await page.$eval("main textarea", (field) => field.value), description);
  await page.click(".urgent-reporting summary");
  await page.waitForSelector(".urgent-reporting details[open] ol");
  await click("Add another deduction");
  await page.locator(".deduction-fields input[name=amount]").fill("175");
  await page.$eval(".deduction-fields input[name=transaction_date]", (field, date) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(field, date);
    field.dispatchEvent(new Event("input", { bubbles: true }));
  }, recentDate(2));
  await page.locator(".deduction-fields input[name=utr]").fill("DEMO-DEBIT-001");
  await audit("Hindi payment details");
  await language("te-IN");
  await click("Continue", "main");
  await ready("Review your report");
  assert.match(await page.$eval("main form .deductions", (section) => section.textContent), /DEMO-DEBIT-001/);
  await click("Create case", "main");
  await ready("Response plan");
  await audit("Telugu response plan");
  await click("Listen to the first action", "main");
  await page.waitForFunction(() => window.fintraceLastAudio?.currentTime > 0);
  assert.match(await page.evaluate(() => new URL(window.fintraceLastAudio.src).pathname), /te-IN-upi-approved\.mp3$/);
  await click("Stop audio", "main");
  await page.waitForFunction(() => window.fintraceLastAudio?.paused);
  await click("Listen slowly", "main");
  await page.waitForFunction(() => window.fintraceLastAudio?.currentTime > 0 && window.fintraceLastAudio.playbackRate === .8);
  await click("Stop audio", "main");
  await page.click(".read-aloud summary");
  assert.match(await page.$eval(".read-aloud details p", (p) => p.textContent), /మీ బ్యాంకుకు ఇప్పుడే ఫోన్ చేయండి/);
  await language("hi-IN");
  await click("Listen to the first action", "main");
  await page.waitForFunction(() => window.fintraceLastAudio?.src.includes("hi-IN-upi-approved.mp3") && window.fintraceLastAudio.currentTime > 0);
  await language("en-IN");
  await page.waitForFunction(() => window.fintraceLastAudio?.paused);
  await click("Listen to the first action", "main");
  await page.waitForFunction(() => window.fintraceLastAudio?.src.includes("en-IN-upi-approved.mp3") && window.fintraceLastAudio.currentTime > 0);
  await click("Stop audio", "main");
  await language("hi-IN");
  await page.click(".timeline-stop:nth-child(1) .timeline-guide-trigger");
  await page.waitForSelector(".step-guide-dialog[open]");
  assert.equal(await page.$$eval(".step-instructions li", (instructions) => instructions.length), 3);
  await page.keyboard.press("Tab");
  assert.equal(await page.$eval(".step-guide-dialog", (modal) => modal.contains(document.activeElement)), true);
  await click("Listen to this step", ".step-guide-dialog");
  await page.waitForFunction(() => window.fintraceLastAudio?.src.endsWith("/audio/step-guides/hi-IN-contact.mp3") && window.fintraceLastAudio.currentTime > 0);
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => window.fintraceLastAudio?.paused && document.activeElement?.classList.contains("timeline-guide-trigger"));
  await language("te-IN");
  for (let index = 2; index <= 4; index++) {
    await page.click(".timeline-stop:nth-child(" + index + ") .timeline-guide-trigger");
    await page.waitForSelector(".step-guide-dialog[open]");
    assert.equal(await page.$$eval(".step-instructions li", (instructions) => instructions.length), 3);
    if (index === 2) {
      assert.ok(await page.$('.step-guide-dialog a[href="tel:1930"]'));
      await audit("Telugu response step guide");
    }
    if (index === 3) {
      await click("Listen slowly", ".step-guide-dialog");
      await page.waitForFunction(() => window.fintraceLastAudio?.src.endsWith("/audio/step-guides/te-IN-evidence.mp3")
        && window.fintraceLastAudio.currentTime > 0 && window.fintraceLastAudio.playbackRate === .8);
      await click("Stop audio", ".step-guide-dialog");
      await click("Open evidence vault", ".step-guide-dialog");
      await ready("Evidence vault");
      await click("Response plan", ".case-nav");
      await ready("Response plan");
      continue;
    }
    if (index === 4) {
      await click("Open complaint draft", ".step-guide-dialog");
      await ready("Complaint draft");
      continue;
    }
    await click("Close guide", ".step-guide-dialog");
    await page.waitForFunction(() => !document.querySelector(".step-guide-dialog[open]"));
  }
  await language("hi-IN");
  await ready("Complaint draft");
  const draft = await page.$eval(".draft-text", (field) => field.value);
  assert.ok(draft.startsWith("विषय:") && draft.includes(description), "Generated Hindi draft lost the original description");
  await audit("Hindi complaint draft");
  await language("te-IN");
  await click("Evidence vault", ".case-nav");
  await ready("Evidence vault");
  const file = await page.$("input[type=file]");
  await file.uploadFile(resolve(process.env.FINTRACE_TEST_RECEIPT || ".local/r4-regression/mc2/synthetic-dataset/evidence/upi-sample-01.png"));
  await click("Save and scan evidence", "main");
  await page.waitForFunction(() => document.querySelector(".scan-result")?.textContent.includes("418235613199"));
  await viewport("Telugu OCR results");
  await click("Review suggestions", ".scan-result");
  await audit("Telugu evidence and OCR");
  await click("Activity", ".case-nav");
  await ready("Activity");
  await audit("Telugu case activity");
  await click("Complaint channels", ".case-nav");
  await ready("Complaint channels");
  await page.click(".urgent-reporting details:last-child > summary");
  await page.locator(".urgent-reporting input[name=amount]").fill("90");
  await page.locator(".urgent-reporting input[name=transaction_date]").fill(recentDate(1));
  await page.locator(".urgent-reporting input[name=utr]").fill("DEMO-DEBIT-002");
  await click("Save deduction to this case", ".urgent-reporting");
  await page.waitForFunction((message) => [...document.querySelectorAll("[role=status]")]
    .some((element) => element.textContent === message), {}, t("Deduction added to this case."));
  await page.evaluate(() => {
    Object.defineProperty(navigator.clipboard, "writeText", {
      configurable: true,
      value: async (text) => { window.copiedComplaint = text; },
    });
  });
  await click("Copy complaint packet");
  await page.waitForFunction(() => window.copiedComplaint?.includes("DEMO-DEBIT-001") && window.copiedComplaint?.includes("DEMO-DEBIT-002"));
  await audit("Telugu bank complaint page");
  await click("Cybercrime police", 'nav[aria-label="' + t("Complaint destinations") + '"]');
  assert.ok(await page.$('main a[href="tel:1930"]'));
  await viewport("Telugu cybercrime complaint page");
  await click("RBI Ombudsman", 'nav[aria-label="' + t("Complaint destinations") + '"]');
  assert.ok(await page.$('main a[href="https://cms.rbi.org.in/"]'));
  assert.equal(await page.$eval('main .tracking-stack .actions button', (button) => button.disabled), true);
  await audit("Telugu RBI complaint page");
  await click("Help", "header");
  await page.waitForSelector("dialog[open]");
  for (let index = 0; index < 3; index++) await click("Next", "dialog");
  assert.match(await page.$eval("dialog p", (p) => p.textContent), /4.*4/);
  await click("Finish", "dialog");
  await click("Saved cases", "header");
  await ready("Saved cases");
  await audit("Telugu saved cases");
  await page.goto(origin + "/login", { waitUntil: "networkidle0" });
  await ready("Sign in to FINTRACE");
  await audit("Telugu sign-in");
  await page.goto(origin + "/signup", { waitUntil: "networkidle0" });
  await ready("Create your account");
  await audit("Telugu signup");
  await language("en-IN");
  await ready("Create your account");
  await audit("English signup");
  await page.click(".brand");
  await ready("Take the next step after fraud.");
  await click("Report fraud", "main");
  await page.click('input[value="no_loss"]');
  await click("Continue", "main");
  await ready("Add the payment details");
  await page.type("main textarea", "A fictional suspicious message arrived, and I did not send any money.");
  await click("Continue", "main");
  await click("Create case", "main");
  await ready("Response plan");
  await page.click(".timeline-stop:nth-child(1) .timeline-guide-trigger");
  await page.waitForSelector(".step-guide-dialog[open]");
  assert.match(await page.$eval(".step-guide-dialog h2", (heading) => heading.textContent), /Secure your UPI account/);
  await click("Close guide", ".step-guide-dialog");
  await page.click(".timeline-stop:nth-child(2) .timeline-guide-trigger");
  await page.waitForSelector(".step-guide-dialog[open]");
  assert.ok(await page.$('.step-guide-dialog a[href$="cyber_suspect.aspx"]'));
  assert.equal(await page.$('.step-guide-dialog a[href="tel:1930"]'), null);
  await audit("English no-loss suspicious-contact guide");
  await click("Close guide", ".step-guide-dialog");
  if (process.argv.includes("--demo-roles")) {
    const data = JSON.parse((await readFile(resolve(".local/r4-demo-credentials.json"), "utf8")).replace(/^\uFEFF/, ""));
    await page.goto(origin + "/login", { waitUntil: "networkidle0" });
    await language("hi-IN");
    await page.type("input[name=email]", data.admin.email);
    await page.type("input[name=password]", data.admin.password);
    await click("Sign in", "main");
    await ready("Administration");
    await page.waitForSelector(".audit-table tbody tr");
    await viewport("Hindi admin");
    assert.ok(await page.evaluate((label) => [...document.querySelectorAll("h2")].some((h) => h.textContent === label), t("Audit log")));
    await click("Sign out", "header");
    await ready("Take the next step after fraud.");
    await page.goto(origin + "/login", { waitUntil: "networkidle0" });
    await page.type("input[name=email]", data.helper.email);
    await page.type("input[name=password]", data.helper.password);
    await click("Sign in", "main");
    await ready("Assigned cases");
    await viewport("Hindi helper workspace");
    await click("Open case", "main");
    await ready("Activity");
    assert.ok(await page.evaluate((label) => ![...document.querySelectorAll(".case-nav button")].some((button) => button.textContent === label), t("Complaint channels")));
    await click("Sign out", "header");
    await ready("Take the next step after fraud.");
    console.log("Hindi admin audit and helper workspace passed at 360 px.");
  }
  assert.deepEqual(errors, []);
  const result = await flow.createFlowResult();
  const scores = result.steps.map(({ name, lhr }) => ({
    name: name || lhr.finalDisplayedUrl,
    score: Math.round(lhr.categories.accessibility.score * 100),
    failed: lhr.categories.accessibility.auditRefs.flatMap(({ id }) => lhr.audits[id].score === 0 ? [id] : []),
  }));
  await writeFile(resolve(out, "scores.json"), JSON.stringify(scores, null, 2));
  await writeFile(resolve(out, "lighthouse.html"), await flow.generateReport());
  console.log(JSON.stringify(scores, null, 2));
  assert.ok(scores.every(({ score }) => score >= 90), "A Lighthouse snapshot fell below 90");
  console.log("R5 passed: three languages, retained inputs, normal and slow audio playback, onboarding, and all checked 360 px screens.");
} finally {
  await browser.close();
}

import assert from "node:assert/strict";
import { summarizeCases } from "./src/tracking-summary.js";

const now = Date.parse("2026-12-19T12:00:00Z");
const cases = [0, 7, 8, 30, 31].map((days) => ({
  created_at: new Date(now - days * 86_400_000).toISOString(),
  status: "open",
}));
cases[0].payee = "Demo Payee";
cases[0].app_name = "Demo UPI";
cases[1].payee = " demo  payee ";
cases[1].app_name = "demo upi";
cases[2].payee = "Single payee";
cases.push({ created_at: cases[0].created_at, status: "closed" });
const insights = summarizeCases(cases, now);
assert.deepEqual(insights.ages, [2, 2, 1]);
assert.deepEqual(insights.payees, [{ name: "Demo Payee", count: 2 }]);
assert.deepEqual(insights.apps, [{ name: "Demo UPI", count: 2 }]);
console.log("R3 insights passed: age boundaries, closed-case exclusion, and normalized recurring names.");

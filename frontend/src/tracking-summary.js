export const statusLabels = {
  open: "Open",
  in_progress: "In progress",
  awaiting_response: "Awaiting response",
  closed: "Closed",
};

export function summarizeCases(cases, now = Date.now()) {
  const ages = [0, 0, 0];
  const payees = new Map();
  const apps = new Map();

  function countName(counts, value) {
    const name = value?.trim().replace(/\s+/g, " ");
    if (!name) return;
    const key = name.toLowerCase();
    const entry = counts.get(key) || { name, count: 0 };
    entry.count += 1;
    counts.set(key, entry);
  }

  for (const item of cases) {
    if (item.status !== "closed") {
      const age = Math.floor((now - new Date(item.created_at).getTime()) / 86_400_000);
      ages[age <= 7 ? 0 : age <= 30 ? 1 : 2] += 1;
    }
    countName(payees, item.payee);
    countName(apps, item.app_name);
  }

  function recurring(counts) {
    return [...counts.values()].filter((entry) => entry.count > 1)
      .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name));
  }

  return { ages, payees: recurring(payees), apps: recurring(apps) };
}

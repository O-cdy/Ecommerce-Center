/** Compact Asia/Shanghai labels for the shared `#oh-updated` slot. */

function parseInstant(value) {
  const raw = String(value || "").trim();
  if (!raw) return null;
  const normalized = /[zZ]|[+-]\d{2}:?\d{2}$/.test(raw) ? raw : `${raw}Z`;
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return null;
  return date;
}

export function formatUpdatedAt(value, locale = "zh") {
  const empty = locale === "en" ? "Updated —" : "更新 —";
  const date = parseInstant(value);
  if (!date) return { text: empty, title: empty };
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(date);
  const get = (type) => (parts.find((part) => part.type === type) || {}).value || "";
  const compact = `${get("month")}-${get("day")} ${get("hour")}:${get("minute")}`;
  const full = `${get("year")}-${get("month")}-${get("day")} ${get("hour")}:${get("minute")} (UTC+8)`;
  const prefix = locale === "en" ? "Updated" : "更新";
  return { text: `${prefix} ${compact}`, title: full };
}

export function shopSubtitle(locale = "zh") {
  return locale === "en" ? "Competitor price monitoring" : "竞品价格监控";
}

export function compactFxText(base, locale = "zh") {
  const code = String(base || "USD").trim() || "USD";
  return locale === "en" ? `FX ${code}` : `汇率 ${code}`;
}

export function projectRows(list) {
  return (list || [])
    .map((row) => ({ id: String(row.id || ""), name: String(row.name || row.id || "") }))
    .filter((row) => row.id);
}

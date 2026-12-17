/** Money / discount / datetime formatters (ES module + window bridge). */

const SHANGHAI_TZ = "Asia/Shanghai";

/** Format ISO/UTC timestamp as Asia/Shanghai `MM-DD HH:mm` (handles trailing Z). */
export function formatDateTime(iso) {
  if (iso == null || iso === "") return "—";
  const raw = String(iso).trim();
  const d = new Date(raw.endsWith("Z") || /[+-]\d{2}:?\d{2}$/.test(raw) ? raw : raw + "Z");
  if (Number.isNaN(d.getTime())) return "—";
  try {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: SHANGHAI_TZ,
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).formatToParts(d);
    const get = (t) => parts.find((p) => p.type === t)?.value || "";
    return `${get("month")}-${get("day")} ${get("hour")}:${get("minute")}`;
  } catch {
    return "—";
  }
}

export function formatMoney(cents, currency) {
  if (cents == null || cents === "") return "—";
  const n = Number(cents) / 100;
  try {
    return new Intl.NumberFormat("zh-CN", { style: "currency", currency: currency || "USD" }).format(n);
  } catch {
    return `${n.toFixed(2)} ${currency || ""}`;
  }
}

export function formatBase(centsBase, baseCurrency = "USD") {
  return formatMoney(centsBase, baseCurrency);
}

export function formatDiscount(rate) {
  if (rate == null || Number.isNaN(Number(rate)) || rate <= 0 || rate >= 1) return "—";
  return `${Math.round(Number(rate) * 100)}%`;
}

export function formatDelta(delta, currency) {
  if (delta == null) return "—";
  const sign = delta > 0 ? "+" : "";
  return sign + formatMoney(delta, currency);
}

if (typeof window !== "undefined") {
  window.SIFormat = { formatMoney, formatBase, formatDiscount, formatDelta, formatDateTime };
}

/** Money / discount formatters (ES module + window bridge). */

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
  window.SIFormat = { formatMoney, formatBase, formatDiscount, formatDelta };
}

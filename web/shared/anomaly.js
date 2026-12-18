/** Shared anomaly flag → Chinese badge (never expose raw enum). */

const FLAG_ZH = {
  placeholder_price: "占位价异常",
  zero_or_negative: "零价/负价异常",
  missing_fx: "缺汇率",
};

export function anomalyBadgeText(flags) {
  const list = Array.isArray(flags) ? flags : flags ? [flags] : [];
  const labels = [];
  for (const f of list) {
    const key = String(f || "").trim();
    if (!key) continue;
    labels.push(FLAG_ZH[key] || "价格异常");
  }
  if (!labels.length) return "";
  return [...new Set(labels)].join(" · ");
}

export function isAnomalyFlags(flags) {
  return Boolean(anomalyBadgeText(flags));
}

export function isAnomalyPrice(latest, display = "native") {
  if (!latest) return false;
  if (isAnomalyFlags(latest.anomaly_flags)) return true;
  const p =
    display === "base"
      ? latest.price_base ?? latest.price_base_raw ?? latest.price
      : latest.price;
  return p != null && Number(p) <= 0;
}

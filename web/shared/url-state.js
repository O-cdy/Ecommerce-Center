/** Query string ↔ board state. */

const DENSITY_KEY = "si_density";

export function readDensity() {
  try {
    const v = localStorage.getItem(DENSITY_KEY);
    return v === "comfortable" ? "comfortable" : "compact";
  } catch {
    return "compact";
  }
}

export function writeDensity(v) {
  const d = v === "comfortable" ? "comfortable" : "compact";
  try {
    localStorage.setItem(DENSITY_KEY, d);
  } catch {
    /* ignore */
  }
  return d;
}

export function readState(search = location.search) {
  const sp = new URLSearchParams(search);
  const st = {
    projectId: sp.get("project_id") || localStorage.getItem("si_project_id") || "",
    days: Number(sp.get("days") || 7),
    brand: sp.get("brand") || "",
    siteId: sp.get("site_id") || "",
    region: sp.get("region") || "",
    q: sp.get("q") || "",
    promo: sp.get("promo") || "",
    available: sp.get("available") || "",
    everAvailable: sp.get("ever_available") || "",
    priceMin: sp.get("price_min") || "",
    priceMax: sp.get("price_max") || "",
    kpi: sp.get("kpi") || "",
    sort: sp.get("sort") || "updated_at",
    order: sp.get("order") || "desc",
    limit: Number(sp.get("limit") || 50),
    offset: Number(sp.get("offset") || 0),
    display: sp.get("display") || "native",
    variantId: sp.get("variant_id") || "",
    insightOpen: sp.get("insight") === "1",
    host: sp.get("host") || "",
    density: readDensity(),
  };
  if (![50, 100, 200].includes(st.limit)) st.limit = 50;
  return st;
}

export function writeState(st, { replace = true, preserve = [] } = {}) {
  const sp = new URLSearchParams(location.search);
  // Drop known board keys then rewrite; keep view= for shell.
  const drop = [
    "project_id",
    "days",
    "brand",
    "site_id",
    "region",
    "q",
    "promo",
    "available",
    "ever_available",
    "price_min",
    "price_max",
    "kpi",
    "sort",
    "order",
    "limit",
    "offset",
    "display",
    "variant_id",
    "insight",
    "host",
    "layout",
  ];
  for (const k of drop) {
    if (!preserve.includes(k)) sp.delete(k);
  }
  const map = {
    project_id: st.projectId,
    days: st.days,
    brand: st.brand,
    site_id: st.siteId,
    region: st.region,
    q: st.q,
    promo: st.promo,
    available: st.available,
    ever_available: st.everAvailable,
    price_min: st.priceMin,
    price_max: st.priceMax,
    kpi: st.kpi,
    sort: st.sort,
    order: st.order,
    limit: st.limit,
    offset: st.offset,
    display: st.display,
    variant_id: st.variantId,
    insight: st.insightOpen ? "1" : "",
    // shell is same-page composition — do not leak host=shell into URL
    host: st.host === "export" ? "export" : st.host === "app" ? "" : "",
  };
  for (const [k, v] of Object.entries(map)) {
    if (v == null || v === "" || v === false) continue;
    if (k === "offset" && Number(v) === 0) continue;
    if (k === "days" && Number(v) === 7) continue;
    if (k === "sort" && v === "updated_at") continue;
    if (k === "order" && v === "desc") continue;
    if (k === "limit" && Number(v) === 50) continue;
    if (k === "display" && v === "native") continue;
    sp.set(k, String(v));
  }
  const qs = sp.toString();
  const url = qs ? `${location.pathname}?${qs}` : location.pathname;
  if (replace) history.replaceState(null, "", url);
  else history.pushState(null, "", url);
  if (st.projectId) localStorage.setItem("si_project_id", st.projectId);
}

export function overviewQuery(st) {
  const sp = new URLSearchParams();
  if (st.days) sp.set("days", st.days);
  if (st.brand) sp.set("brand", st.brand);
  if (st.siteId) sp.set("site_id", st.siteId);
  if (st.region) sp.set("region", st.region);
  if (st.q) sp.set("q", st.q);
  if (st.promo) sp.set("promo", st.promo);
  if (st.available) sp.set("available", st.available);
  if (st.everAvailable) sp.set("ever_available", st.everAvailable);
  if (st.priceMin) sp.set("price_min", st.priceMin);
  if (st.priceMax) sp.set("price_max", st.priceMax);
  return sp.toString();
}

export function skusQuery(st) {
  const sp = new URLSearchParams(overviewQuery(st));
  if (st.kpi) sp.set("kpi", st.kpi);
  if (st.sort) sp.set("sort", st.sort);
  if (st.order) sp.set("order", st.order);
  if (st.limit) sp.set("limit", st.limit);
  if (st.offset) sp.set("offset", st.offset);
  if (st.display) sp.set("display", st.display);
  return sp.toString();
}

/** @deprecated iframe shell bridge removed in scheme B */
export function notifyShell() {}
export function listenShellMessages() {}

/** Query string ↔ board state. */
import { pick, readQuery, writeQuery } from "./query-state.js";
import { marketCode } from "./board-i18n.js";

export const BOARD_QUERY_KEYS = [
  "project_id",
  "days",
  "brand",
  "site_id",
  "region",
  "market",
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
  "view_mode",
];

/** Map sort across SKU ↔ product aggregate views.
 * price↔price_min, discount↔discount_max; delta / variant_count → updated_at when unsupported.
 */
export function mapSortForView(sort, listView) {
  const s = sort || "updated_at";
  if (listView === "product") {
    if (s === "price" || s === "price_min") return "price_min";
    if (s === "discount" || s === "discount_max") return "discount_max";
    if (s === "variant_count") return "variant_count";
    if (s === "updated_at" || s === "first_seen_at") return "updated_at";
    // delta and any unknown → updated_at
    return "updated_at";
  }
  if (s === "price_min") return "price";
  if (s === "discount_max") return "discount";
  if (s === "variant_count") return "updated_at";
  if (["price", "delta", "discount", "updated_at", "first_seen_at"].includes(s)) return s;
  return "updated_at";
}

export function readState(search = location.search) {
  const sp = readQuery(search);
  void pick;
  let listView = sp.get("view_mode") || "sku";
  if (listView !== "product") listView = "sku";
  const rawSort = sp.get("sort") || "updated_at";
  const st = {
    projectId: sp.get("project_id") || localStorage.getItem("si_project_id") || "",
    days: Number(sp.get("days") || 7),
    brand: sp.get("brand") || "",
    siteId: sp.get("site_id") || "",
    region: sp.get("region") || "",
    market: marketCode(sp.get("market") || "") || "",
    q: sp.get("q") || "",
    promo: sp.get("promo") || "",
    available: sp.get("available") || "",
    everAvailable: sp.get("ever_available") || "",
    priceMin: sp.get("price_min") || "",
    priceMax: sp.get("price_max") || "",
    kpi: sp.get("kpi") || "",
    sort: mapSortForView(rawSort, listView),
    order: sp.get("order") || "desc",
    limit: Number(sp.get("limit") || 50),
    offset: Number(sp.get("offset") || 0),
    display: sp.get("display") || "native",
    variantId: sp.get("variant_id") || "",
    insightOpen: sp.get("insight") === "1",
    host: sp.get("host") || "",
    listView,
    density: "compact",
  };
  if (![50, 100, 200].includes(st.limit)) st.limit = 50;
  return st;
}

export function writeState(st, { replace = true, preserve = [] } = {}) {
  const sp = new URLSearchParams(location.search);
  const drop = [
    "project_id",
    "days",
    "brand",
    "site_id",
    "region",
    "market",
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
    "view_mode",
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
    market: st.market,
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
    view_mode: st.listView === "product" ? "product" : "",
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
  void writeQuery;
}

export function overviewQuery(st) {
  const sp = new URLSearchParams();
  if (st.days) sp.set("days", st.days);
  if (st.brand) sp.set("brand", st.brand);
  if (st.siteId) sp.set("site_id", st.siteId);
  if (st.region) sp.set("region", st.region);
  if (st.market) sp.set("market", st.market);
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
  if (st.listView === "product") sp.set("group_by", "product");
  return sp.toString();
}

/** Board filters to pass when expanding product variants (aligned with parent count). */
export function variantsFilterQuery(st) {
  const sp = new URLSearchParams();
  if (st.days) sp.set("days", st.days);
  if (st.brand) sp.set("brand", st.brand);
  if (st.siteId) sp.set("site_id", st.siteId);
  if (st.region) sp.set("region", st.region);
  if (st.market) sp.set("market", st.market);
  if (st.q) sp.set("q", st.q);
  if (st.promo) sp.set("promo", st.promo);
  if (st.available) sp.set("available", st.available);
  if (st.kpi) sp.set("kpi", st.kpi);
  if (st.display) sp.set("display", st.display);
  return sp.toString();
}

/** @deprecated */
export function writeDensity() {
  return "compact";
}
export function readDensity() {
  return "compact";
}
export function notifyShell() {}
export function listenShellMessages() {}

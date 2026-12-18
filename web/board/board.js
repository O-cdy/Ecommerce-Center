import { apiFetch } from "../shared/api.js";
import { renderDataTable } from "../shared/components/data-table.js";
import { renderFilterBar } from "../shared/components/filter-bar.js";
import { renderInsightStrip } from "../shared/components/insight-strip.js";
import { renderKpiStrip } from "../shared/components/kpi-strip.js";
import { renderPagination } from "../shared/components/pagination.js";
import { renderSkuCards } from "../shared/components/sku-cards.js";
import { renderSkuDrawer } from "../shared/components/sku-drawer.js";
import { renderStateBanner } from "../shared/components/state-banner.js";
import { overviewQuery, readState, skusQuery, writeState } from "../shared/url-state.js";

const state = readState();
let overviewCache = null;
let overviewKey = "";
let detailCache = null;
let pageSkus = [];
let pageTotal = 0;
let drawerOpen = false;
let navSeq = 0;

function applyHost() {
  const h = state.host || "app";
  document.body.dataset.host = ["app", "shell", "export"].includes(h) ? h : "app";
  // Shell passes outer-viewport layout so iframe width (e.g. 1060 under 1280+rail) does not
  // flip desktop lock vs narrow scroll incorrectly.
  if (h === "shell" && (state.layout === "desktop" || state.layout === "narrow")) {
    document.body.dataset.layout = state.layout;
  } else {
    delete document.body.dataset.layout;
  }
}

async function loadOverview(force = false) {
  if (!state.projectId) return null;
  const key = overviewQuery(state);
  if (!force && overviewCache && overviewKey === key) return overviewCache;
  overviewCache = await apiFetch("overview", `/api/projects/${state.projectId}/overview?${key}`);
  overviewKey = key;
  return overviewCache;
}

async function loadSkus() {
  if (!state.projectId) return { skus: [], total: 0 };
  return apiFetch("skus", `/api/projects/${state.projectId}/skus?${skusQuery(state)}`);
}

async function loadDetail(variantId, window = "30") {
  detailCache = await apiFetch(
    "detail",
    `/api/projects/${state.projectId}/skus/${variantId}?window=${encodeURIComponent(window)}`
  );
  return detailCache;
}

function patch(partial) {
  Object.assign(state, partial);
  writeState(state);
  refresh();
}

function globalIndexOf(variantId) {
  const local = pageSkus.findIndex((s) => s.variant_id === variantId);
  if (local < 0) return -1;
  return state.offset + local;
}

function drawerPosition(variantId) {
  const g = globalIndexOf(variantId);
  return {
    index: g,
    total: pageTotal,
    hasPrev: g > 0,
    hasNext: g >= 0 && g < pageTotal - 1,
  };
}

function isFormFocus() {
  const el = document.activeElement;
  if (!el) return false;
  const tag = (el.tagName || "").toUpperCase();
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  if (el.isContentEditable) return true;
  return Boolean(el.closest && el.closest("[contenteditable=true]"));
}

async function navigateDrawer(delta) {
  if (!drawerOpen || !state.variantId) return;
  const g = globalIndexOf(state.variantId);
  if (g < 0) return;
  const target = g + delta;
  if (target < 0 || target >= pageTotal) return;
  const seq = ++navSeq;
  const pageStart = state.offset;
  const pageEnd = state.offset + pageSkus.length - 1;
  if (target < pageStart || target > pageEnd) {
    const newOffset = Math.floor(target / state.limit) * state.limit;
    state.offset = newOffset;
    writeState(state);
    const sk = await loadSkus();
    if (seq !== navSeq) return;
    pageSkus = sk.skus || [];
    pageTotal = sk.total || 0;
    // re-render list quietly
    const ov = overviewCache || (await loadOverview());
    const fxBase = (ov && ov.fx_meta && ov.fx_meta.base) || "USD";
    renderDataTable(document.getElementById("table-root"), {
      skus: pageSkus,
      display: state.display,
      fxBase,
      onOpen: openDrawer,
    });
    renderSkuCards(document.getElementById("sku-cards"), {
      skus: pageSkus,
      display: state.display,
      fxBase,
      onOpen: openDrawer,
    });
    renderPagination(document.getElementById("pager"), {
      total: pageTotal,
      limit: state.limit,
      offset: state.offset,
      onChange: (p) => patch(p),
    });
  }
  if (seq !== navSeq) return;
  const local = target - state.offset;
  const row = pageSkus[local];
  if (!row) return;
  await openDrawer(row.variant_id, true);
}

async function refresh() {
  applyHost();
  writeState(state);
  const banner = document.getElementById("state-banner");
  const kpiRoot = document.getElementById("kpi-strip");
  const insightRoot = document.getElementById("insight-strip");
  const filterRoot = document.getElementById("filter-bar");
  const tableRoot = document.getElementById("table-root");
  const cardsRoot = document.getElementById("sku-cards");
  const pagerRoot = document.getElementById("pager");
  const drawerRoot = document.getElementById("sku-drawer");

  if (!state.projectId) {
    renderStateBanner(banner, { status: "empty", message: "请选择项目" });
    return;
  }
  renderStateBanner(banner, { status: "loading" });
  try {
    const [ov, sk] = await Promise.all([loadOverview(), loadSkus()]);
    pageSkus = sk.skus || [];
    pageTotal = sk.total || 0;
    const fxBase = (ov.fx_meta && ov.fx_meta.base) || "USD";
    document.getElementById("fx-meta").textContent = `FX ${ov.fx_meta?.source || ""} · ${ov.fx_meta?.as_of || ""} · ${fxBase}`;
    renderKpiStrip(kpiRoot, {
      kpi: ov.kpi,
      active: state.kpi,
      excluded: ov.excluded_anomaly_count,
      fxBase,
      onSelect: (kpi) => patch({ kpi, offset: 0 }),
    });
    renderInsightStrip(insightRoot, {
      insight: ov.insight,
      collapsed: state.insightCollapsed,
      onToggle: (collapsed) => patch({ insightCollapsed: collapsed }),
      onOpenVariant: (id) => openDrawer(id),
    });
    renderFilterBar(filterRoot, {
      state,
      facets: ov.facets,
      onChange: (p) => patch(p),
    });
    if (!sk.skus.length) {
      renderStateBanner(banner, { status: "empty", message: "无匹配 SKU" });
    } else {
      renderStateBanner(banner, { status: "ready" });
    }
    renderDataTable(tableRoot, {
      skus: sk.skus,
      display: state.display,
      fxBase,
      onOpen: openDrawer,
    });
    renderSkuCards(cardsRoot, {
      skus: sk.skus,
      display: state.display,
      fxBase,
      onOpen: openDrawer,
    });
    renderPagination(pagerRoot, {
      total: sk.total,
      limit: state.limit,
      offset: state.offset,
      onChange: (p) => patch(p),
    });
    if (state.variantId) await openDrawer(state.variantId, false);
    else {
      drawerOpen = false;
      renderSkuDrawer(drawerRoot, { open: false });
    }
  } catch (e) {
    if (e.name === "AbortError") return;
    renderStateBanner(banner, {
      status: "error",
      message: e.message || String(e),
      onRetry: () => refresh(),
    });
  }
}

function paintDrawer(variantId, detail) {
  const drawerRoot = document.getElementById("sku-drawer");
  drawerOpen = true;
  renderSkuDrawer(drawerRoot, {
    open: true,
    detail,
    display: state.display,
    position: drawerPosition(variantId),
    onClose: () => {
      drawerOpen = false;
      state.variantId = "";
      writeState(state);
      renderSkuDrawer(drawerRoot, { open: false });
    },
    onPrev: () => navigateDrawer(-1),
    onNext: () => navigateDrawer(1),
    onWindow: async (w) => {
      state._window = w;
      const d = await loadDetail(variantId, w);
      paintDrawer(variantId, d);
    },
  });
}

async function openDrawer(variantId, setUrl = true) {
  if (setUrl) {
    state.variantId = variantId;
    writeState(state);
  } else {
    state.variantId = variantId;
  }
  try {
    const detail = await loadDetail(variantId, state._window || "30");
    paintDrawer(variantId, detail);
  } catch (e) {
    if (e.name !== "AbortError") console.error(e);
  }
}

function onKey(ev) {
  if (!drawerOpen) return;
  if (isFormFocus()) return;
  if (ev.key === "Escape") {
    ev.preventDefault();
    document.getElementById("drawer-close")?.click();
    return;
  }
  if (ev.key === "ArrowDown") {
    ev.preventDefault();
    navigateDrawer(1);
  } else if (ev.key === "ArrowUp") {
    ev.preventDefault();
    navigateDrawer(-1);
  }
}

async function boot() {
  applyHost();
  const h = await apiFetch("health", "/api/health");
  document.getElementById("display-name").textContent = h.display_name || "shop-intel";
  const projects = (await apiFetch("projects", "/api/projects")).projects || [];
  const sel = document.getElementById("project-select");
  sel.replaceChildren();
  for (const p of projects) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.name;
    if (p.id === state.projectId) opt.selected = true;
    sel.appendChild(opt);
  }
  if (!state.projectId && projects[0]) state.projectId = projects[0].id;
  sel.value = state.projectId;
  document.getElementById("project-label").textContent = sel.selectedOptions[0]?.textContent || "—";
  sel.onchange = () => {
    patch({ projectId: sel.value, offset: 0, variantId: "" });
    syncHopLinks();
  };
  function syncHopLinks() {
    const a = document.getElementById("hop-admin");
    if (!a) return;
    const pid = state.projectId || "";
    a.href = pid ? `/web/admin/?project_id=${encodeURIComponent(pid)}` : "/web/admin/";
  }
  syncHopLinks();
  document.getElementById("refresh").onclick = () => {
    overviewCache = null;
    refresh();
  };
  window.addEventListener("popstate", () => {
    Object.assign(state, readState());
    refresh();
  });
  window.addEventListener("keydown", onKey);
  await refresh();
}

boot().catch((e) => {
  const banner = document.getElementById("state-banner");
  renderStateBanner(banner, { status: "error", message: String(e), onRetry: () => location.reload() });
});

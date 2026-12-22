import { apiFetch } from "../shared/api.js";
import { renderDataTable } from "../shared/components/data-table.js";
import { renderFilterBar } from "../shared/components/filter-bar.js";
import { renderKpiStrip } from "../shared/components/kpi-strip.js";
import { renderPagination } from "../shared/components/pagination.js";
import { renderSkuCards } from "../shared/components/sku-cards.js";
import { renderSkuDrawer } from "../shared/components/sku-drawer.js";
import { renderStateBanner } from "../shared/components/state-banner.js";
import {
  mapSortForView,
  overviewQuery,
  readState,
  skusQuery,
  variantsFilterQuery,
  writeState,
} from "../shared/url-state.js";

const DESKTOP_MIN = 1024;

function ensureBoardDom(root) {
  root.innerHTML = "";
  root.className = "board-host pane";
  root.innerHTML = `
    <div class="board-canvas oh-board-canvas">
      <div class="oh-progress-bar" hidden></div>
      <div id="state-banner" class="state-banner" hidden></div>
      <section class="oh-card board-kpi-card">
        <div id="kpi-strip" class="kpi-strip-host"></div>
      </section>
      <section class="oh-card board-main-card">
        <div id="filter-bar" class="filter-bar-host"></div>
        <div id="table-root" class="table-host"></div>
        <div id="sku-cards" class="sku-cards" aria-live="polite"></div>
        <footer id="pager" class="pager-host board-pager"></footer>
      </section>
    </div>
  `;
  let drawer = document.getElementById("sku-drawer");
  if (!drawer) {
    drawer = document.createElement("aside");
    drawer.id = "sku-drawer";
    drawer.className = "sku-drawer";
    drawer.hidden = true;
    document.body.appendChild(drawer);
  }
  return root;
}

/**
 * Mount Board into root. opts: { projectId, host, display, onFxMeta, onProjectChange }
 */
export async function mountBoard(root, opts = {}) {
  ensureBoardDom(root);
  const state = readState();
  if (opts.projectId) state.projectId = opts.projectId;
  if (opts.host) state.host = opts.host;
  if (opts.display) state.display = opts.display;

  let overviewCache = null;
  let overviewKey = "";
  let detailCache = null;
  let pageSkus = [];
  let pageProducts = [];
  let pageTotal = 0;
  let drawerOpen = false;
  let drawerSource = "";
  let drawerStack = [];
  let lastFocus = null;
  let navSeq = 0;
  let destroyed = false;
  let expandedProducts = {};
  let productChildren = {};
  let loadingProductId = "";
  let hasPainted = false;
  let refreshSeq = 0;

  function applyLayoutAttr() {
    const host = state.host || "app";
    document.body.dataset.host = ["app", "shell", "export"].includes(host) ? host : "app";
    const layout = window.innerWidth >= DESKTOP_MIN ? "viewport-fit" : "scroll";
    document.body.dataset.layout = layout;
    document.body.dataset.density = "compact";
    document.body.dataset.listView = state.listView === "product" ? "product" : "sku";
  }

  function forceSkuView(partial = {}) {
    return {
      ...partial,
      listView: "sku",
      sort: mapSortForView(partial.sort || state.sort, "sku"),
      offset: partial.offset != null ? partial.offset : 0,
    };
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
      state.offset = Math.floor(target / state.limit) * state.limit;
      writeState(state);
      const sk = await loadSkus();
      if (seq !== navSeq || destroyed) return;
      pageSkus = sk.skus || [];
      pageTotal = sk.total || 0;
      const ov = overviewCache || (await loadOverview());
      const fxBase = (ov && ov.fx_meta && ov.fx_meta.base) || "USD";
      paintLists(pageSkus, fxBase);
      renderPagination(document.getElementById("pager"), {
        total: pageTotal,
        limit: state.limit,
        offset: state.offset,
        onChange: (p) => patch(p),
      });
    }
    if (seq !== navSeq || destroyed) return;
    const local = target - state.offset;
    const row = pageSkus[local];
    if (!row) return;
    await openDrawer(row.variant_id, true);
  }

  async function toggleProduct(productId) {
    if (expandedProducts[productId]) {
      delete expandedProducts[productId];
      paintLists(pageSkus, (overviewCache && overviewCache.fx_meta && overviewCache.fx_meta.base) || "USD");
      return;
    }
    expandedProducts[productId] = true;
    if (!productChildren[productId]) {
      loadingProductId = productId;
      paintLists(pageSkus, (overviewCache && overviewCache.fx_meta && overviewCache.fx_meta.base) || "USD");
      try {
        const q = variantsFilterQuery(state);
        const data = await apiFetch(
          "expand-variants",
          `/api/projects/${state.projectId}/products/${productId}/variants?limit=15&offset=0&${q}`
        );
        productChildren[productId] = data.variants || [];
      } catch (e) {
        console.error(e);
        productChildren[productId] = [];
      } finally {
        loadingProductId = "";
      }
    }
    paintLists(pageSkus, (overviewCache && overviewCache.fx_meta && overviewCache.fx_meta.base) || "USD");
  }

  function paintLists(skus, fxBase) {
    const listView = state.listView === "product" ? "product" : "sku";
    renderDataTable(document.getElementById("table-root"), {
      skus: listView === "sku" ? skus : [],
      products: listView === "product" ? pageProducts : [],
      listView,
      display: state.display,
      fxBase,
      sort: state.sort,
      order: state.order,
      density: "compact",
      expanded: expandedProducts,
      children: productChildren,
      loadingProductId,
      onOpen: openDrawer,
      onSort: (next) => patch({ ...next, offset: 0 }),
      onToggleProduct: (id) => toggleProduct(id),
      onOpenProduct: (p) => {
        if (p.sample_variant_id) openDrawer(p.sample_variant_id, true, "fold");
      },
    });
    renderSkuCards(document.getElementById("sku-cards"), {
      skus: listView === "sku" ? skus : [],
      products: listView === "product" ? pageProducts : [],
      listView,
      display: state.display,
      fxBase,
      onOpen: openDrawer,
    });
  }

  function setRefreshUi(on) {
    const canvas = document.querySelector(".board-canvas");
    const progress = canvas && canvas.querySelector(".oh-progress-bar");
    if (canvas) canvas.classList.toggle("is-refreshing", on);
    if (progress) progress.hidden = !on;
  }

  function paintSkeleton() {
    const banner = document.getElementById("state-banner");
    const kpiRoot = document.getElementById("kpi-strip");
    const tableRoot = document.getElementById("table-root");
    if (banner) {
      banner.hidden = true;
      banner.className = "state-banner";
      banner.replaceChildren();
    }
    if (kpiRoot) kpiRoot.innerHTML = '<div class="oh-skeleton"></div>';
    if (tableRoot) tableRoot.innerHTML = '<div class="oh-skeleton"></div>';
  }

  async function refresh() {
    if (destroyed) return;
    applyLayoutAttr();
    writeState(state);
    const banner = document.getElementById("state-banner");
    const kpiRoot = document.getElementById("kpi-strip");
    const filterRoot = document.getElementById("filter-bar");
    const pagerRoot = document.getElementById("pager");
    const drawerRoot = document.getElementById("sku-drawer");
    const seq = ++refreshSeq;
    let delayTimer = null;

    if (!state.projectId) {
      renderStateBanner(banner, { status: "empty", message: "请选择项目" });
      return;
    }
    if (!hasPainted) paintSkeleton();
    else {
      delayTimer = setTimeout(() => {
        if (!destroyed && seq === refreshSeq) setRefreshUi(true);
      }, 150);
    }
    try {
      const [ov, sk] = await Promise.all([loadOverview(), loadSkus()]);
      if (destroyed || seq !== refreshSeq) return;
      pageSkus = sk.skus || [];
      pageProducts = sk.products || [];
      pageTotal = sk.total || 0;
      const fxBase = (ov.fx_meta && ov.fx_meta.base) || "USD";
      const asOf = String(ov.fx_meta?.as_of || "");
      const locale = document.documentElement.lang === "en" ? "en" : "zh";
      const fxText = locale === "en" ? `FX ${fxBase}` : `汇率 ${fxBase}`;
      if (opts.onFxMeta) {
        opts.onFxMeta(fxText, {
          title: `汇率来源 ${ov.fx_meta?.source || "—"} · as_of ${asOf || "—"} · base ${fxBase}`,
        });
      }
      if (opts.onUpdatedAt) opts.onUpdatedAt(ov.updated_at || null);

      const kpiActive = state.kpi === "promo" || state.promo === "true" ? "promo" : state.kpi;
      renderKpiStrip(kpiRoot, {
        kpi: ov.kpi,
        active: kpiActive,
        excluded: ov.excluded_anomaly_count,
        fxBase,
        insight: ov.insight,
        insightOpen: Boolean(state.insightOpen),
        insightTitle: (ov.insight && ov.insight.title) || "当前筛选异动",
        onInsightToggle: (open) => patch(forceSkuView({ insightOpen: open })),
        onOpenVariant: (id) => {
          patch(forceSkuView({}));
          openDrawer(id, true, "insight");
        },
        onSelect: (kpi) => {
          if (kpi === "promo") patch(forceSkuView({ kpi: "promo", promo: "true" }));
          else if (kpi === "") {
            const clear = forceSkuView({ kpi: "" });
            if (state.promo === "true") clear.promo = "";
            patch(clear);
          } else patch(forceSkuView({ kpi, promo: state.promo === "true" ? "" : state.promo }));
        },
      });
      const paintFilter = () =>
        renderFilterBar(filterRoot, {
          state,
          facets: ov.facets,
          total: pageTotal,
          onChange: (p) => patch(p),
          onListView: (mode) => {
            const nextView = mode === "product" ? "product" : "sku";
            expandedProducts = {};
            productChildren = {};
            patch({
              listView: nextView,
              sort: mapSortForView(state.sort, nextView),
              offset: 0,
            });
          },
        });
      paintFilter();
      const empty =
        state.listView === "product" ? !(pageProducts && pageProducts.length) : !(pageSkus && pageSkus.length);
      if (empty) {
        renderStateBanner(banner, {
          status: "empty",
          message: state.listView === "product" ? "无匹配产品" : "无匹配 SKU",
        });
      } else {
        renderStateBanner(banner, { status: "ready" });
      }
      paintLists(pageSkus, fxBase);
      renderPagination(pagerRoot, {
        total: sk.total,
        limit: state.limit,
        offset: state.offset,
        onChange: (p) => patch(p),
      });
      hasPainted = true;
      if (state.variantId) await openDrawer(state.variantId, false, drawerSource || "url");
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
    } finally {
      if (delayTimer) clearTimeout(delayTimer);
      if (seq === refreshSeq) setRefreshUi(false);
    }
  }

  function paintDrawer(variantId, detail) {
    const drawerRoot = document.getElementById("sku-drawer");
    drawerOpen = true;
    const pos = drawerPosition(variantId);
    const hint =
      pos.index < 0 ? (drawerSource === "insight" ? "来自 Insight 异动" : "直达详情") : "";
    renderSkuDrawer(drawerRoot, {
      open: true,
      detail,
      display: state.display,
      position: pos,
      sourceHint: hint,
      projectId: state.projectId,
      canGoBack: drawerStack.length > 0,
      onBack: () => {
        const prev = drawerStack.pop();
        if (prev) openDrawer(prev, true, "back", { pushStack: false });
      },
      onClose: () => {
        drawerOpen = false;
        drawerSource = "";
        drawerStack = [];
        state.variantId = "";
        writeState(state);
        renderSkuDrawer(drawerRoot, { open: false });
        if (lastFocus && lastFocus.focus) {
          try {
            lastFocus.focus();
          } catch {
            /* ignore */
          }
        }
      },
      onPrev: () => navigateDrawer(-1),
      onNext: () => navigateDrawer(1),
      onOpenVariant: (id) => openDrawer(id, true, "cross", { pushStack: true }),
      onWindow: async (w) => {
        state._window = w;
        const d = await loadDetail(variantId, w);
        paintDrawer(variantId, d);
      },
    });
  }

  async function openDrawer(variantId, setUrl = true, source = "list", opts = {}) {
    lastFocus = document.activeElement;
    const pushStack = opts.pushStack === true;
    if (pushStack && state.variantId && state.variantId !== variantId) {
      drawerStack.push(state.variantId);
    }
    if (source === "list" || source === "url" || source === "fold" || source === "insight") {
      if (!pushStack) drawerStack = [];
    }
    drawerSource = source;
    state.variantId = variantId;
    if (setUrl) writeState(state);
    try {
      const detail = await loadDetail(variantId, state._window || "30");
      if (!destroyed) paintDrawer(variantId, detail);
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

  function onResize() {
    applyLayoutAttr();
  }

  function onPop() {
    Object.assign(state, readState());
    if (opts.projectId) state.projectId = opts.projectId;
    refresh();
  }

  window.addEventListener("keydown", onKey);
  window.addEventListener("resize", onResize);
  window.addEventListener("popstate", onPop);
  applyLayoutAttr();
  await refresh();

  return {
    refresh: () => {
      overviewCache = null;
      return refresh();
    },
    setDisplay(display) {
      patch({ display });
    },
    setProjectId(id) {
      state.projectId = id;
      if (opts.onProjectChange) opts.onProjectChange(id);
      patch({ projectId: id, offset: 0, variantId: "" });
    },
    destroy() {
      destroyed = true;
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("popstate", onPop);
      const pop = document.getElementById("insight-popover");
      if (pop) pop.hidden = true;
    },
  };
}

async function bootStandalone() {
  const { mountOhTopbar, readLocale } = await import("/web/vendor/oh/topbar.js");
  const { compactFxText, formatUpdatedAt, projectRows, shopSubtitle } = await import(
    "/web/shared/topbar-time.js"
  );
  try {
    const locale = readLocale();
    document.documentElement.lang = locale === "en" ? "en" : "zh-CN";
  } catch {
    document.documentElement.lang = "zh-CN";
  }
  const state = readState();
  const host = state.host === "export" ? "export" : "app";
  document.body.dataset.host = host;

  const health = await apiFetch("health", "/api/health");
  let changelogEntries = [];
  try {
    changelogEntries = (await apiFetch("changelog", "/web/changelog.json")).entries || [];
  } catch {
    changelogEntries = [];
  }
  const locale = document.documentElement.lang === "en" ? "en" : "zh";
  const productName = (health.names && health.names[locale]) || health.display_name || "Ecommerce Center";
  const projects = projectRows((await apiFetch("projects", "/api/projects")).projects || []);
  if (!state.projectId && projects[0]) state.projectId = projects[0].id;

  const topRoot = document.getElementById("oh-topbar-root");
  const viewRoot = document.getElementById("view-root") || document.getElementById("board-root");

  const displaySeg = document.createElement("div");
  displaySeg.className = "oh-topbar__seg";
  displaySeg.innerHTML = `
    <button type="button" data-display="native" aria-pressed="${state.display !== "base"}">${locale === "en" ? "Native" : "原币"}</button>
    <button type="button" data-display="base" aria-pressed="${state.display === "base"}">USD</button>
  `;
  const fxBadge = document.createElement("span");
  fxBadge.className = "oh-topbar__fx";
  fxBadge.id = "fx-meta";
  fxBadge.textContent = compactFxText("USD", locale);

  let boardApi = null;
  let topbar = mountOhTopbar(topRoot, {
    brandText: productName,
    subtitle: shopSubtitle(locale),
    mode: host === "export" ? "export" : "standalone",
    showViewSeg: host !== "export",
    changelog: {
      entries: changelogEntries,
      seenKey: "oh-changelog-seen:shop-intel",
      version: (changelogEntries[0] && (changelogEntries[0].version || changelogEntries[0].date)) || "",
    },
    view: "board",
    projects: host === "export" ? null : projects,
    projectId: state.projectId,
    updatedAt: null,
    fxBadge,
    displaySeg,
    exportHref:
      host === "export"
        ? null
        : `/web/board/?project_id=${encodeURIComponent(state.projectId || "")}&host=export`,
    navigateAdmin: false,
    onProjectChange: (id) => {
      state.projectId = id;
      localStorage.setItem("si_project_id", state.projectId);
      boardApi && boardApi.setProjectId(state.projectId);
    },
    onLocaleChange: () => {
      const next = document.documentElement.lang === "en" ? "en" : "zh";
      const name = (health.names && health.names[next]) || health.display_name || "Ecommerce Center";
      const brand = document.querySelector(".oh-topbar__brand");
      if (brand) brand.textContent = name;
      if (topbar && topbar.setSubtitle) topbar.setSubtitle(shopSubtitle(next));
      document.title = `看板 · ${name}`;
      boardApi && boardApi.refresh && boardApi.refresh();
    },
    onViewChange: (v) => {
      if (v === "admin") {
        location.href = `/web/shell/?view=admin&project_id=${encodeURIComponent(state.projectId || "")}`;
      }
    },
    onRefresh: () => boardApi && boardApi.refresh(),
  });

  displaySeg.querySelectorAll("button").forEach((btn) => {
    btn.onclick = () => {
      displaySeg.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", "false"));
      btn.setAttribute("aria-pressed", "true");
      boardApi && boardApi.setDisplay(btn.dataset.display);
    };
  });

  boardApi = await mountBoard(viewRoot, {
    projectId: state.projectId,
    host,
    display: state.display,
    onFxMeta: (text, meta) => topbar.setFxText(text, meta),
    onUpdatedAt: (iso) => {
      const label = formatUpdatedAt(iso, document.documentElement.lang === "en" ? "en" : "zh");
      topbar.setUpdatedAt(label.text, label.title);
    },
  });
  document.title = `看板 · ${productName}`;
}

const isBoardPage =
  /\/web\/board\/?$/.test(location.pathname) || document.body?.dataset?.page === "board";
if (isBoardPage) {
  bootStandalone().catch((e) => {
    const root = document.getElementById("view-root") || document.body;
    root.textContent = String(e);
  });
}

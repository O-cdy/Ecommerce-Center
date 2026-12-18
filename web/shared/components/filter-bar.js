import { clear, el } from "../dom.js";
import { iconHtml } from "/web/vendor/oh/icons.js";

const SKU_SORT_OPTS = [
  ["updated_at", "更新时间"],
  ["price", "价格"],
  ["delta", "日变幅"],
  ["discount", "折扣"],
  ["first_seen_at", "首次入库"],
];
const PRODUCT_SORT_OPTS = [
  ["updated_at", "更新时间"],
  ["price_min", "价格"],
  ["discount_max", "折扣"],
  ["variant_count", "规格数"],
];

const PRICE_PRESETS = [
  { label: "不限", min: "", max: "" },
  { label: "$0–100", min: "0", max: "100" },
  { label: "$100–300", min: "100", max: "300" },
  { label: "$300–500", min: "300", max: "500" },
  { label: "$500+", min: "500", max: "" },
];

function moreFilterCount(state) {
  let n = 0;
  if (state.siteId) n += 1;
  if (state.available) n += 1;
  if (state.promo) n += 1;
  if (state.priceMin || state.priceMax) n += 1;
  if (state.days && Number(state.days) !== 7) n += 1;
  return n;
}

/** Portal helpers: panel lives on document.body so filter-bar overflow cannot clip it. */
let _morePortalCleanup = null;

function positionFilterMorePanel(panel, anchor) {
  if (!panel || !anchor) return;
  panel.hidden = false;
  panel.style.visibility = "hidden";
  panel.style.left = "0px";
  panel.style.top = "0px";
  const pw = Math.max(panel.offsetWidth || 320, 280);
  const ph = Math.max(panel.offsetHeight || 200, 180);
  const r = anchor.getBoundingClientRect();
  let left = r.left;
  let top = r.bottom + 6;
  if (left + pw > window.innerWidth - 8) {
    left = Math.max(8, window.innerWidth - pw - 8);
  }
  if (left < 8) left = 8;
  if (top + ph > window.innerHeight - 8) {
    top = Math.max(8, r.top - ph - 6);
  }
  panel.style.left = `${Math.round(left)}px`;
  panel.style.top = `${Math.round(top)}px`;
  panel.style.visibility = "";
}

function closeFilterMorePortal() {
  if (_morePortalCleanup) {
    _morePortalCleanup();
    _morePortalCleanup = null;
  }
  const panel = document.getElementById("filter-more-panel");
  if (panel) {
    panel.hidden = true;
    panel.remove();
  }
  const btn = document.getElementById("filter-more");
  if (btn) btn.setAttribute("aria-expanded", "false");
}

function openFilterMorePortal(panel, anchor) {
  if (_morePortalCleanup) {
    _morePortalCleanup();
    _morePortalCleanup = null;
  }
  const stale = document.getElementById("filter-more-panel");
  if (stale && stale !== panel) stale.remove();
  if (!panel.isConnected) document.body.appendChild(panel);
  panel.hidden = false;
  anchor.setAttribute("aria-expanded", "true");
  positionFilterMorePanel(panel, anchor);

  const onDoc = (ev) => {
    if (panel.contains(ev.target) || anchor.contains(ev.target)) return;
    closeFilterMorePortal();
  };
  const onKey = (ev) => {
    if (ev.key === "Escape") {
      ev.preventDefault();
      closeFilterMorePortal();
      anchor.focus();
    }
  };
  const onResize = () => {
    if (panel.hidden || !panel.isConnected) return;
    positionFilterMorePanel(panel, anchor);
  };
  // next tick so the opening click does not immediately close
  setTimeout(() => document.addEventListener("click", onDoc), 0);
  document.addEventListener("keydown", onKey);
  window.addEventListener("resize", onResize);
  _morePortalCleanup = () => {
    document.removeEventListener("click", onDoc);
    document.removeEventListener("keydown", onKey);
    window.removeEventListener("resize", onResize);
  };
}

function countriesForMarket(facets, market) {
  const groups = facets.regions || [];
  if (!market) {
    const all = [];
    for (const g of groups) {
      for (const r of g.regions || []) all.push({ ...r, group: g.group });
    }
    return all;
  }
  const g = groups.find((x) => x.group === market);
  return (g?.regions || []).map((r) => ({ ...r, group: market }));
}

export function renderFilterBar(root, { state, facets = {}, total = null, onChange, onListView } = {}) {
  clear(root);
  const bar = el("div", { className: "filter-bar", id: "filter-bar-row" });

  const qWrap = el("div", { className: "filter-search" });
  qWrap.innerHTML = iconHtml("search");
  const q = el("input", {
    type: "search",
    id: "filter-q",
    value: state.q || "",
    placeholder: "搜索标题 / 变体规格 / SKU",
    "aria-label": "搜索标题、变体规格或 SKU",
    onChange: (e) => onChange({ q: e.target.value, offset: 0 }),
  });
  qWrap.appendChild(q);

  const market = el(
    "select",
    {
      id: "filter-market",
      "aria-label": "市场",
      onChange: (e) => {
        const nextMarket = e.target.value;
        let nextRegion = state.region || "";
        if (nextMarket && nextRegion) {
          const ok = countriesForMarket(facets, nextMarket).some(
            (r) => (r.value || "").toUpperCase() === nextRegion.toUpperCase()
          );
          if (!ok) nextRegion = "";
        }
        let nextSite = state.siteId || "";
        if ((nextMarket || nextRegion) && nextSite) {
          const match = (facets.sites || []).find((s) => s.value === nextSite);
          if (match) {
            const siteRegion = (match.region || "").toUpperCase();
            if (nextRegion && siteRegion !== nextRegion.toUpperCase()) nextSite = "";
            else if (nextMarket && !nextRegion) {
              const ok = countriesForMarket(facets, nextMarket).some(
                (r) => (r.value || "").toUpperCase() === siteRegion
              );
              if (!ok) nextSite = "";
            }
          }
        }
        onChange({ market: nextMarket, region: nextRegion, siteId: nextSite, offset: 0 });
      },
    },
    [
      el("option", { value: "", text: "全部市场" }),
      ...(facets.markets || []).map((m) =>
        el("option", {
          value: m.value,
          selected: state.market === m.value,
          text: `${m.label || m.value} (${m.count})`,
        })
      ),
    ]
  );

  const countryOpts = countriesForMarket(facets, state.market);
  const country = el(
    "select",
    {
      id: "filter-region",
      "aria-label": "国家",
      onChange: (e) => {
        const nextRegion = e.target.value;
        let nextSite = state.siteId || "";
        if (nextRegion && nextSite) {
          const match = (facets.sites || []).find((s) => s.value === nextSite);
          if (match && (match.region || "").toUpperCase() !== nextRegion.toUpperCase()) nextSite = "";
        }
        onChange({ region: nextRegion, siteId: nextSite, offset: 0 });
      },
    },
    [
      el("option", { value: "", text: "全部国家" }),
      ...countryOpts.map((r) =>
        el("option", {
          value: r.value,
          selected: state.region === r.value,
          text: `${r.label || r.value} (${r.count})`,
        })
      ),
    ]
  );

  const brand = el(
    "select",
    {
      id: "filter-brand",
      "aria-label": "品牌",
      onChange: (e) => {
        const nextBrand = e.target.value;
        let nextSite = state.siteId || "";
        if (nextBrand && nextSite) {
          const match = (facets.sites || []).find((s) => s.value === nextSite);
          if (match && (match.brand || "") !== nextBrand) nextSite = "";
        }
        onChange({ brand: nextBrand, siteId: nextSite, offset: 0 });
      },
    },
    [
      el("option", { value: "", text: "全部品牌" }),
      ...(facets.brands || []).map((b) =>
        el("option", { value: b.value, selected: state.brand === b.value, text: `${b.value} (${b.count})` })
      ),
    ]
  );

  const moreN = moreFilterCount(state);
  const moreWrap = el("div", { className: "filter-more-wrap" });
  // Tear down any previous portal from last paint
  closeFilterMorePortal();
  const moreBtn = el("button", {
    type: "button",
    className: "btn wide filter-more-btn",
    id: "filter-more",
    "aria-expanded": "false",
    "aria-haspopup": "dialog",
    "aria-controls": "filter-more-panel",
    text: moreN ? `更多筛选 (${moreN})` : "更多筛选",
  });

  const sitesForSelect = (facets.sites || []).filter((s) => {
    if (state.brand && (s.brand || "") !== state.brand) return false;
    if (state.region && (s.region || "").toUpperCase() !== state.region.toUpperCase()) return false;
    if (state.market && !state.region) {
      const ok = countriesForMarket(facets, state.market).some(
        (r) => (r.value || "").toUpperCase() === (s.region || "").toUpperCase()
      );
      if (!ok) return false;
    }
    return true;
  });
  const byBrand = new Map();
  for (const s of sitesForSelect) {
    const b = s.brand || "其他";
    if (!byBrand.has(b)) byBrand.set(b, []);
    byBrand.get(b).push(s);
  }
  const siteChildren = [el("option", { value: "", text: "全部站点" })];
  for (const [b, list] of [...byBrand.entries()].sort((a, c) => a[0].localeCompare(c[0]))) {
    siteChildren.push(
      el(
        "optgroup",
        { label: b },
        list.map((s) =>
          el("option", {
            value: s.value,
            selected: state.siteId === s.value,
            text: `${s.label || s.value} (${s.count})`,
          })
        )
      )
    );
  }
  const site = el(
    "select",
    { id: "filter-site", "aria-label": "站点", onChange: (e) => onChange({ siteId: e.target.value, offset: 0 }) },
    siteChildren
  );

  const available = el(
    "select",
    {
      id: "filter-available",
      "aria-label": "库存",
      onChange: (e) => onChange({ available: e.target.value, offset: 0 }),
    },
    [
      el("option", { value: "", selected: !state.available, text: "库存不限" }),
      el("option", { value: "true", selected: state.available === "true", text: "仅可售" }),
      el("option", { value: "false", selected: state.available === "false", text: "仅缺货" }),
    ]
  );

  const promo = el(
    "select",
    {
      id: "filter-promo",
      "aria-label": "促销",
      onChange: (e) => {
        const v = e.target.value;
        const next = { promo: v, offset: 0 };
        if (v === "true") next.kpi = "promo";
        else if (state.kpi === "promo") next.kpi = "";
        onChange(next);
      },
    },
    [
      el("option", { value: "", selected: !state.promo, text: "促销不限" }),
      el("option", { value: "true", selected: state.promo === "true" || state.kpi === "promo", text: "仅促销" }),
      el("option", { value: "false", selected: state.promo === "false", text: "非促销" }),
    ]
  );

  const pricePresetValue = (() => {
    for (const p of PRICE_PRESETS) {
      if (String(state.priceMin || "") === p.min && String(state.priceMax || "") === p.max) return `${p.min}|${p.max}`;
    }
    return "custom";
  })();
  const priceBand = el(
    "select",
    {
      id: "filter-price-band",
      "aria-label": "USD 价格带",
      onChange: (e) => {
        const [min, max] = (e.target.value || "|").split("|");
        onChange({ priceMin: min || "", priceMax: max || "", offset: 0 });
      },
    },
    [
      ...PRICE_PRESETS.map((p) =>
        el("option", {
          value: `${p.min}|${p.max}`,
          selected: pricePresetValue === `${p.min}|${p.max}`,
          text: p.label,
        })
      ),
      pricePresetValue === "custom"
        ? el("option", {
            value: `${state.priceMin || ""}|${state.priceMax || ""}`,
            selected: true,
            text: `自定义 ${state.priceMin || "…"}–${state.priceMax || "…"}`,
          })
        : null,
    ]
  );

  const days = el(
    "select",
    {
      id: "filter-days",
      "aria-label": "时间窗口",
      onChange: (e) => onChange({ days: Number(e.target.value), offset: 0 }),
    },
    [7, 14, 30, 90].map((d) =>
      el("option", { value: String(d), selected: Number(state.days) === d, text: d === 7 ? "近7天" : `近${d}天` })
    )
  );

  const panel = el(
    "div",
    {
      className: "filter-more-panel",
      id: "filter-more-panel",
      role: "dialog",
      "aria-label": "更多筛选",
      hidden: true,
    },
    [
      el("label", { className: "filter-more-field" }, [el("span", { text: "站点" }), site]),
      el("label", { className: "filter-more-field" }, [el("span", { text: "库存" }), available]),
      el("label", { className: "filter-more-field" }, [el("span", { text: "促销" }), promo]),
      el("label", { className: "filter-more-field" }, [el("span", { text: "USD 价格带" }), priceBand]),
      el("label", { className: "filter-more-field" }, [el("span", { text: "时间窗" }), days]),
    ]
  );
  moreBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    const isOpen = panel.isConnected && !panel.hidden;
    if (isOpen) closeFilterMorePortal();
    else openFilterMorePortal(panel, moreBtn);
  });
  moreWrap.appendChild(moreBtn);

  const listView = state.listView === "product" ? "product" : "sku";
  const viewSeg = el("div", {
    className: "list-view-seg oh-seg",
    id: "list-view-seg",
    role: "group",
    "aria-label": "列表视图",
  });
  viewSeg.append(
    el("button", {
      type: "button",
      "data-view-mode": "sku",
      title: "SKU 视图",
      "aria-label": "SKU 视图",
      "aria-pressed": listView === "sku",
      text: "SKU",
      onClick: () => onListView && onListView("sku"),
    }),
    el("button", {
      type: "button",
      "data-view-mode": "product",
      title: "按产品聚合",
      "aria-label": "按产品聚合",
      "aria-pressed": listView === "product",
      text: "聚合",
      onClick: () => onListView && onListView("product"),
    })
  );

  const sortOpts = listView === "product" ? PRODUCT_SORT_OPTS : SKU_SORT_OPTS;
  const sort = el(
    "select",
    {
      id: "filter-sort",
      className: "card-sort-control",
      "aria-label": "排序字段",
      onChange: (e) => onChange({ sort: e.target.value, offset: 0 }),
    },
    sortOpts.map(([v, t]) => el("option", { value: v, selected: state.sort === v, text: t }))
  );
  const order = el(
    "select",
    {
      id: "filter-order",
      className: "card-sort-control",
      "aria-label": "排序方向",
      onChange: (e) => onChange({ order: e.target.value, offset: 0 }),
    },
    [
      el("option", { value: "desc", selected: state.order === "desc", text: "降序" }),
      el("option", { value: "asc", selected: state.order === "asc", text: "升序" }),
    ]
  );

  const hit =
    total != null
      ? el("span", { className: "filter-hit muted", id: "filter-hit", text: `匹配 ${total} 条` })
      : null;

  bar.append(
    qWrap,
    market,
    country,
    brand,
    moreWrap,
    viewSeg,
    el("span", { className: "card-sort-field" }, [sort]),
    el("span", { className: "card-sort-field" }, [order]),
    hit
  );
  root.appendChild(bar);

  const chips = [];
  if (state.q) chips.push(["关键词", state.q, { q: "" }]);
  if (state.market) chips.push(["市场", state.market, { market: "", region: "", siteId: "" }]);
  if (state.region) {
    const lab = countryOpts.find((r) => r.value === state.region);
    chips.push(["国家", lab?.label || state.region, { region: "", siteId: "" }]);
  }
  if (state.brand) chips.push(["品牌", state.brand, { brand: "", siteId: "" }]);
  if (state.siteId) {
    const lab = (facets.sites || []).find((s) => s.value === state.siteId);
    chips.push(["站点", lab?.label || state.siteId, { siteId: "" }]);
  }
  if (state.available === "true") chips.push(["库存", "仅可售", { available: "" }]);
  if (state.available === "false") chips.push(["库存", "仅缺货", { available: "" }]);
  if (state.promo === "true" || state.kpi === "promo") chips.push(["促销", "仅促销", { promo: "", kpi: "" }]);
  if (state.promo === "false") chips.push(["促销", "非促销", { promo: "" }]);
  if (state.priceMin || state.priceMax) {
    chips.push([
      "价格带",
      `$${state.priceMin || "0"}–${state.priceMax || "+"}`,
      { priceMin: "", priceMax: "" },
    ]);
  }
  if (state.days && Number(state.days) !== 7) chips.push(["时间窗", `近${state.days}天`, { days: 7 }]);
  if (state.kpi && state.kpi !== "promo") chips.push(["KPI", state.kpi, { kpi: "" }]);

  const chipHost = el("div", {
    className: "filter-chips",
    id: "filter-chips",
    hidden: chips.length === 0,
  });
  if (chips.length) {
    for (const [k, v, clearPartial] of chips) {
      chipHost.appendChild(
        el("button", {
          type: "button",
          className: "filter-chip",
          text: `${k}: ${v} ×`,
          onClick: () => onChange({ ...clearPartial, offset: 0 }),
        })
      );
    }
    chipHost.appendChild(
      el("button", {
        type: "button",
        className: "btn wide",
        id: "filter-clear",
        text: "清空筛选",
        onClick: () =>
          onChange({
            q: "",
            brand: "",
            siteId: "",
            region: "",
            market: "",
            promo: "",
            kpi: "",
            available: "",
            everAvailable: "",
            priceMin: "",
            priceMax: "",
            days: 7,
            offset: 0,
          }),
      })
    );
  }
  root.appendChild(chipHost);
}

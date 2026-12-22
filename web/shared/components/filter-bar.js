import { clear, el } from "../dom.js";
import { iconHtml } from "/web/vendor/oh/icons.js";
import { kpiLabel, marketCode, marketLabel, t } from "../board-i18n.js";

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

/** Drawer helpers: overlay + reset / apply / close, never clipped by filter-bar overflow. */
let _morePortalCleanup = null;

function closeFilterMorePortal() {
  if (_morePortalCleanup) {
    _morePortalCleanup();
    _morePortalCleanup = null;
  }
  const overlay = document.getElementById("filter-more-overlay");
  if (overlay) overlay.remove();
  const panel = document.getElementById("filter-more-panel");
  if (panel) panel.remove();
  const btn = document.getElementById("filter-more");
  if (btn) btn.setAttribute("aria-expanded", "false");
}

function openFilterMorePortal(panel, anchor) {
  if (_morePortalCleanup) {
    _morePortalCleanup();
    _morePortalCleanup = null;
  }
  closeFilterMorePortal();
  const overlay = el("div", { className: "filter-more-overlay", id: "filter-more-overlay" });
  overlay.addEventListener("click", (ev) => {
    if (ev.target === overlay) closeFilterMorePortal();
  });
  if (!panel.isConnected) document.body.appendChild(panel);
  document.body.appendChild(overlay);
  panel.hidden = false;
  anchor.setAttribute("aria-expanded", "true");

  const onKey = (ev) => {
    if (ev.key === "Escape") {
      ev.preventDefault();
      closeFilterMorePortal();
      anchor.focus();
    }
  };
  document.addEventListener("keydown", onKey);
  _morePortalCleanup = () => {
    document.removeEventListener("keydown", onKey);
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
  const code = marketCode(market);
  const g = groups.find((x) => marketCode(x.group) === code);
  return (g?.regions || []).map((r) => ({ ...r, group: code }));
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
    placeholder: t("搜索标题 / 变体规格 / SKU", "Search title / variant / SKU"),
    "aria-label": t("搜索标题、变体规格或 SKU", "Search title, variant, or SKU"),
    onChange: (e) => onChange({ q: e.target.value, offset: 0 }),
  });
  qWrap.appendChild(q);

  const market = el(
    "select",
    {
      id: "filter-market",
      "aria-label": t("市场", "Market"),
      onChange: (e) => {
        const nextMarket = marketCode(e.target.value) || e.target.value;
        let nextRegion = state.region || "";
        if (nextMarket && nextRegion) {
              const ok = countriesForMarket(facets, marketCode(nextMarket) || nextMarket).some(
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
              const ok = countriesForMarket(facets, marketCode(nextMarket) || nextMarket).some(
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
      el("option", { value: "", text: t("全部市场", "All markets") }),
      ...(facets.markets || []).map((m) =>
        el("option", {
          value: marketCode(m.value) || m.value,
          selected: marketCode(state.market) === marketCode(m.value),
          text: `${marketLabel(m.value)} (${m.count})`,
        })
      ),
    ]
  );

  const countryOpts = countriesForMarket(facets, marketCode(state.market) || state.market);
  const country = el(
    "select",
    {
      id: "filter-region",
      "aria-label": t("国家", "Country"),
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
      el("option", { value: "", text: t("全部国家", "All countries") }),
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
      "aria-label": t("品牌", "Brand"),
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
      el("option", { value: "", text: t("全部品牌", "All brands") }),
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
    text: moreN ? t(`更多筛选 (${moreN})`, `More filters (${moreN})`) : t("更多筛选", "More filters"),
  });

  const sitesForSelect = (facets.sites || []).filter((s) => {
    if (state.brand && (s.brand || "") !== state.brand) return false;
    if (state.region && (s.region || "").toUpperCase() !== state.region.toUpperCase()) return false;
    if (state.market && !state.region) {
      const ok = countriesForMarket(facets, marketCode(state.market) || state.market).some(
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
  const siteChildren = [el("option", { value: "", text: t("全部站点", "All sites") })];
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
    { id: "filter-site", "aria-label": t("站点", "Site") },
    siteChildren
  );

  const available = el(
    "select",
    {
      id: "filter-available",
      "aria-label": t("库存", "Stock"),
    },
    [
      el("option", { value: "", selected: !state.available, text: t("库存不限", "Any stock") }),
      el("option", { value: "true", selected: state.available === "true", text: t("仅可售", "In stock only") }),
      el("option", { value: "false", selected: state.available === "false", text: t("仅缺货", "Out of stock only") }),
    ]
  );

  const promo = el(
    "select",
    {
      id: "filter-promo",
      "aria-label": t("促销", "Promo"),
    },
    [
      el("option", { value: "", selected: !state.promo, text: t("促销不限", "Any promo") }),
      el("option", { value: "true", selected: state.promo === "true" || state.kpi === "promo", text: t("仅促销", "Promo only") }),
      el("option", { value: "false", selected: state.promo === "false", text: t("非促销", "Not promo") }),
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
      "aria-label": t("USD 价格带", "USD price band"),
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
            text: t(`自定义 ${state.priceMin || "…"}–${state.priceMax || "…"}`, `Custom ${state.priceMin || "…"}–${state.priceMax || "…"}`),
          })
        : null,
    ]
  );

  const days = el(
    "select",
    {
      id: "filter-days",
      "aria-label": t("时间窗口", "Time window"),
    },
    [7, 14, 30, 90].map((d) =>
      el("option", {
        value: String(d),
        selected: Number(state.days) === d,
        text: d === 7 ? t("近7天", "Last 7 days") : t(`近${d}天`, `Last ${d} days`),
      })
    )
  );

  const panel = el(
    "div",
    {
      className: "filter-more-panel",
      id: "filter-more-panel",
      role: "dialog",
      "aria-modal": "true",
      "aria-label": t("更多筛选", "More filters"),
      hidden: true,
    },
    [
      el("div", { className: "filter-more-head" }, [
        el("strong", { text: t("更多筛选", "More filters") }),
      ]),
      el("label", { className: "filter-more-field" }, [el("span", { text: t("站点", "Site") }), site]),
      el("label", { className: "filter-more-field" }, [el("span", { text: t("库存", "Stock") }), available]),
      el("label", { className: "filter-more-field" }, [el("span", { text: t("促销", "Promo") }), promo]),
      el("label", { className: "filter-more-field" }, [el("span", { text: t("USD 价格带", "USD price band") }), priceBand]),
      el("label", { className: "filter-more-field" }, [el("span", { text: t("时间窗", "Window") }), days]),
      el("div", { className: "filter-more-actions" }, [
        el("button", {
          type: "button",
          className: "btn wide",
          id: "filter-more-reset",
          text: t("重置", "Reset"),
          onClick: () => {
            site.value = "";
            available.value = "";
            promo.value = "";
            priceBand.value = "|";
            days.value = "7";
          },
        }),
        el("button", {
          type: "button",
          className: "btn wide",
          id: "filter-more-close",
          text: t("关闭", "Close"),
          onClick: () => closeFilterMorePortal(),
        }),
        el("button", {
          type: "button",
          className: "btn primary wide",
          id: "filter-more-apply",
          text: t("应用", "Apply"),
          onClick: () => {
            const [min, max] = (priceBand.value || "|").split("|");
            const next = {
              siteId: site.value,
              available: available.value,
              promo: promo.value,
              priceMin: min || "",
              priceMax: max || "",
              days: Number(days.value) || 7,
              offset: 0,
            };
            if (promo.value === "true") next.kpi = "promo";
            else if (state.kpi === "promo") next.kpi = "";
            closeFilterMorePortal();
            onChange(next);
          },
        }),
      ]),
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
    "aria-label": t("列表视图", "List view"),
  });
  viewSeg.append(
    el("button", {
      type: "button",
      "data-view-mode": "sku",
      title: t("SKU 视图", "SKU view"),
      "aria-label": t("SKU 视图", "SKU view"),
      "aria-pressed": listView === "sku",
      text: "SKU",
      onClick: () => onListView && onListView("sku"),
    }),
    el("button", {
      type: "button",
      "data-view-mode": "product",
      title: t("按产品聚合", "Group by product"),
      "aria-label": t("按产品聚合", "Group by product"),
      "aria-pressed": listView === "product",
      text: t("聚合", "Grouped"),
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
    sortOpts.map(([v, label]) => el("option", { value: v, selected: state.sort === v, text: label }))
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
      el("option", { value: "desc", selected: state.order === "desc", text: t("降序", "Descending") }),
      el("option", { value: "asc", selected: state.order === "asc", text: t("升序", "Ascending") }),
    ]
  );

  const hit =
    total != null
      ? el("span", { className: "filter-hit muted", id: "filter-hit", text: t(`匹配 ${total} 条`, `${total} matches`) })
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
  if (state.q) chips.push([t("关键词", "Keyword"), state.q, { q: "" }]);
  if (state.market) chips.push([t("市场", "Market"), marketLabel(state.market), { market: "", region: "", siteId: "" }]);
  if (state.region) {
    const lab = countryOpts.find((r) => r.value === state.region);
    chips.push([t("国家", "Country"), lab?.label || state.region, { region: "", siteId: "" }]);
  }
  if (state.brand) chips.push([t("品牌", "Brand"), state.brand, { brand: "", siteId: "" }]);
  if (state.siteId) {
    const lab = (facets.sites || []).find((s) => s.value === state.siteId);
    chips.push([t("站点", "Site"), lab?.label || state.siteId, { siteId: "" }]);
  }
  if (state.available === "true") chips.push([t("库存", "Stock"), t("仅可售", "In stock only"), { available: "" }]);
  if (state.available === "false") chips.push([t("库存", "Stock"), t("仅缺货", "Out of stock only"), { available: "" }]);
  if (state.promo === "true" || state.kpi === "promo") chips.push([t("促销", "Promo"), t("仅促销", "Promo only"), { promo: "", kpi: "" }]);
  if (state.promo === "false") chips.push([t("促销", "Promo"), t("非促销", "Not promo"), { promo: "" }]);
  if (state.priceMin || state.priceMax) {
    chips.push([
      t("价格带", "Price band"),
      `$${state.priceMin || "0"}–${state.priceMax || "+"}`,
      { priceMin: "", priceMax: "" },
    ]);
  }
  if (state.days && Number(state.days) !== 7) chips.push([t("时间窗", "Window"), t(`近${state.days}天`, `Last ${state.days} days`), { days: 7 }]);
  if (state.kpi && state.kpi !== "promo") chips.push([t("指标", "KPI"), kpiLabel(state.kpi), { kpi: "" }]);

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
        text: t("清空筛选", "Clear filters"),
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

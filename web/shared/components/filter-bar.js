import { clear, el } from "../dom.js";
import { iconHtml } from "/web/vendor/oh/icons.js"; // search icon in filter-search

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

export function renderFilterBar(root, { state, facets = {}, onChange, onListView } = {}) {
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

  const regionChildren = [el("option", { value: "", text: "市场/国家" })];
  for (const g of facets.regions || []) {
    const label = g.group || g.label || "其他";
    const members = g.regions || [];
    if (members.length) {
      regionChildren.push(
        el(
          "optgroup",
          { label: `${label} (${g.count || 0})` },
          members.map((r) =>
            el("option", {
              value: r.value,
              selected: state.region === r.value,
              text: `${r.value} (${r.count})`,
            })
          )
        )
      );
    }
  }
  const region = el(
    "select",
    {
      id: "filter-region",
      "aria-label": "市场/国家",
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
    regionChildren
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

  const sitesForSelect = (facets.sites || []).filter((s) => {
    if (state.brand && (s.brand || "") !== state.brand) return false;
    if (state.region && (s.region || "").toUpperCase() !== state.region.toUpperCase()) return false;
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

  const listView = state.listView === "product" ? "product" : "sku";
  const viewSeg = el("div", {
    className: "oh-density-seg oh-seg",
    id: "list-view-seg",
    role: "group",
    "aria-label": "列表视图",
  });
  const skuBtn = el("button", {
    type: "button",
    "data-view-mode": "sku",
    title: "SKU 视图",
    "aria-label": "SKU 视图",
    "aria-pressed": listView === "sku",
    text: "SKU 视图",
    onClick: () => onListView && onListView("sku"),
  });
  const prodBtn = el("button", {
    type: "button",
    "data-view-mode": "product",
    title: "按产品聚合",
    "aria-label": "按产品聚合",
    "aria-pressed": listView === "product",
    text: "按产品聚合",
    onClick: () => onListView && onListView("product"),
  });
  viewSeg.append(skuBtn, prodBtn);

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

  bar.append(
    qWrap,
    region,
    brand,
    site,
    promo,
    days,
    el("span", { className: "card-sort-field" }, [sort]),
    el("span", { className: "card-sort-field" }, [order]),
    viewSeg
  );
  root.appendChild(bar);

  const chips = [];
  if (state.q) chips.push(["关键词", state.q, { q: "" }]);
  if (state.region) chips.push(["市场", state.region, { region: "", siteId: "" }]);
  if (state.brand) chips.push(["品牌", state.brand, { brand: "", siteId: "" }]);
  if (state.siteId) {
    const lab = (facets.sites || []).find((s) => s.value === state.siteId);
    chips.push(["站点", lab?.label || state.siteId, { siteId: "" }]);
  }
  if (state.promo === "true" || state.kpi === "promo") chips.push(["促销", "仅促销", { promo: "", kpi: "" }]);
  if (state.promo === "false") chips.push(["促销", "非促销", { promo: "" }]);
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
            promo: "",
            kpi: "",
            available: "",
            everAvailable: "",
            priceMin: "",
            priceMax: "",
            offset: 0,
          }),
      })
    );
  }
  root.appendChild(chipHost);
}

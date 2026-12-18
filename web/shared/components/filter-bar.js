import { clear, el } from "../dom.js";

const SORT_OPTS = [
  ["updated_at", "更新时间"],
  ["price", "价格"],
  ["delta", "日变幅"],
  ["discount", "折扣"],
  ["first_seen_at", "首次入库"],
];

export function renderFilterBar(root, { state, facets = {}, onChange, onDensity } = {}) {
  clear(root);
  const bar = el("div", { className: "filter-bar", id: "filter-bar-row" });

  function field(label, control, cls = "") {
    return el("label", { className: "field inline" + (cls ? ` ${cls}` : "") }, [
      el("span", { text: label }),
      control,
    ]);
  }

  const q = el("input", {
    type: "search",
    id: "filter-q",
    value: state.q || "",
    placeholder: "搜索标题/SKU",
    onChange: (e) => onChange({ q: e.target.value, offset: 0 }),
  });

  const regionChildren = [el("option", { value: "", text: "全部市场" })];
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
    } else if (g.value) {
      regionChildren.push(
        el("option", {
          value: g.value,
          selected: state.region === g.value,
          text: `${label} (${g.count || 0})`,
        })
      );
    }
  }
  const region = el(
    "select",
    {
      id: "filter-region",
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
        list.map((s) => {
          const label = s.label || s.value;
          return el("option", {
            value: s.value,
            selected: state.siteId === s.value,
            text: `${label} (${s.count})`,
          });
        })
      )
    );
  }
  const site = el(
    "select",
    { id: "filter-site", onChange: (e) => onChange({ siteId: e.target.value, offset: 0 }) },
    siteChildren
  );

  const promo = el(
    "select",
    {
      id: "filter-promo",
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
    { id: "filter-days", onChange: (e) => onChange({ days: Number(e.target.value), offset: 0 }) },
    [7, 14, 30, 90].map((d) => el("option", { value: String(d), selected: Number(state.days) === d, text: `${d}天` }))
  );

  const density = state.density === "comfortable" ? "comfortable" : "compact";
  const densityBtn = el("button", {
    type: "button",
    className: "icon-btn density-btn",
    id: "density-toggle",
    title: density === "compact" ? "紧凑（点按切换舒适）" : "舒适（点按切换紧凑）",
    "aria-label": "密度",
    "aria-pressed": density === "comfortable",
    text: density === "compact" ? "≡" : "☰",
    onClick: () => {
      const next = density === "compact" ? "comfortable" : "compact";
      onDensity && onDensity(next);
    },
  });

  // Compact sort for card / narrow layout (shares sort/order URL).
  const sort = el(
    "select",
    {
      id: "filter-sort",
      className: "card-sort-control",
      onChange: (e) => onChange({ sort: e.target.value, offset: 0 }),
    },
    SORT_OPTS.map(([v, t]) => el("option", { value: v, selected: state.sort === v, text: t }))
  );
  const order = el(
    "select",
    {
      id: "filter-order",
      className: "card-sort-control",
      onChange: (e) => onChange({ order: e.target.value, offset: 0 }),
    },
    [
      el("option", { value: "desc", selected: state.order === "desc", text: "降序" }),
      el("option", { value: "asc", selected: state.order === "asc", text: "升序" }),
    ]
  );

  bar.append(
    field("搜索", q),
    field("市场", region),
    field("品牌", brand),
    field("站点", site),
    field("促销", promo),
    field("窗口", days),
    field("排序", sort, "card-sort-field"),
    field("方向", order, "card-sort-field"),
    densityBtn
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
    style: chips.length ? "" : "height:0;margin:0;overflow:hidden",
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

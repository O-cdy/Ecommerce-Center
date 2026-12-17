import { clear, el } from "../dom.js";

export function renderFilterBar(root, { state, facets = {}, onChange } = {}) {
  clear(root);
  const bar = el("div", { className: "filter-bar" });

  function field(label, control) {
    return el("label", { className: "field inline" }, [el("span", { text: label }), control]);
  }

  const q = el("input", {
    type: "search",
    value: state.q || "",
    placeholder: "搜索标题/SKU",
    onChange: (e) => onChange({ q: e.target.value, offset: 0 }),
  });
  const days = el(
    "select",
    { onChange: (e) => onChange({ days: Number(e.target.value), offset: 0 }) },
    [7, 14, 30, 90].map((d) => el("option", { value: String(d), selected: Number(state.days) === d, text: `${d}天` }))
  );
  const brand = el(
    "select",
    {
      onChange: (e) => {
        const nextBrand = e.target.value;
        // Cascade: clear site if it no longer belongs to selected brand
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
  const sitesForSelect = (facets.sites || []).filter((s) => !state.brand || (s.brand || "") === state.brand);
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
  const display = el("select", { onChange: (e) => onChange({ display: e.target.value }) }, [
    el("option", { value: "native", selected: state.display === "native", text: "原币" }),
    el("option", { value: "base", selected: state.display === "base", text: "基准币" }),
  ]);
  const sort = el("select", { onChange: (e) => onChange({ sort: e.target.value, offset: 0 }) }, [
    ["updated_at", "更新时间"],
    ["price", "价格"],
    ["delta", "日变幅"],
    ["discount", "折扣"],
    ["first_seen_at", "首次入库"],
  ].map(([v, t]) => el("option", { value: v, selected: state.sort === v, text: t })));
  const order = el("select", { onChange: (e) => onChange({ order: e.target.value }) }, [
    el("option", { value: "desc", selected: state.order === "desc", text: "降序" }),
    el("option", { value: "asc", selected: state.order === "asc", text: "升序" }),
  ]);
  const promo = el("select", { onChange: (e) => onChange({ promo: e.target.value, offset: 0 }) }, [
    el("option", { value: "", selected: !state.promo, text: "促销不限" }),
    el("option", { value: "true", selected: state.promo === "true", text: "仅促销" }),
    el("option", { value: "false", selected: state.promo === "false", text: "非促销" }),
  ]);

  bar.append(
    field("关键词", q),
    field("窗口", days),
    field("品牌", brand),
    field("站点", site),
    field("展示", display),
    field("排序", sort),
    field("方向", order),
    field("促销", promo)
  );
  root.appendChild(bar);
}

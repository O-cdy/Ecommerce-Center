import { clear, el } from "../dom.js";
import { formatDateTime, formatDiscount, formatMoney } from "../format.js";

export function renderDataTable(root, { skus = [], display = "native", fxBase = "USD", onOpen } = {}) {
  clear(root);
  const wrap = el("div", { className: "table-wrap desktop-only" });
  const table = el("table", {});
  const thead = el("thead", {}, [
    el("tr", {}, ["产品", "SKU", "品牌", "到手价", "划线", "日变幅", "折扣", "可售", "采集"].map((t) => el("th", { text: t }))),
  ]);
  const tbody = el("tbody", {});
  if (!skus.length) {
    tbody.appendChild(el("tr", {}, [el("td", { colSpan: "9", className: "muted", text: "无数据" })]));
  } else {
    for (const s of skus) {
      const price = display === "base" ? s.price_base : s.price;
      const cur = display === "base" ? fxBase : s.currency;
      const compare = display === "base" ? (s.compare_at_price != null && s.price ? (s.price_base != null && s.price ? (s.compare_at_price / s.price) * s.price_base : null) : null) : s.compare_at_price;
      const flags = (s.anomaly_flags || []).join(",");
      const tr = el(
        "tr",
        {
          className: flags ? "row-anomaly" : "",
          onClick: () => onOpen && onOpen(s.variant_id),
        },
        [
          el("td", {}, [
            el("span", { text: s.title || s.handle || "—" }),
            flags ? el("span", { className: "pill warn", text: "异常" }) : null,
          ]),
          el("td", { text: s.sku || "—" }),
          el("td", { text: s.brand || "—" }),
          el("td", { text: formatMoney(price, cur) }),
          el("td", { text: formatMoney(compare, cur) }),
          el("td", { text: s.delta_native == null ? "—" : String(s.delta_native) }),
          el("td", { text: s.is_valid_promo ? formatDiscount(s.discount_rate) : "—" }),
          el("td", { text: s.available ? "是" : "否" }),
          el("td", { text: formatDateTime(s.captured_at) }),
        ]
      );
      tbody.appendChild(tr);
    }
  }
  table.append(thead, tbody);
  wrap.appendChild(table);
  root.appendChild(wrap);
}

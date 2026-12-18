import { clear, el } from "../dom.js";
import { formatDateTime, formatDiscount, formatDelta, formatDeltaPct, formatMoney } from "../format.js";

function siteLabel(s, skus) {
  const region = (s.region || "").trim();
  const domain = shortDomain(s.base_url);
  if (!region) return domain || "—";
  const same = (skus || []).filter(
    (x) => (x.brand || "") === (s.brand || "") && (x.region || "") === region && x.site_id !== s.site_id
  );
  if (same.length && domain) return `${region} · ${domain}`;
  return region;
}

function shortDomain(baseUrl) {
  let s = (baseUrl || "").trim();
  if (!s) return "";
  if (s.includes("://")) s = s.split("://", 2)[1];
  s = s.split("/", 1)[0].split("@").pop() || "";
  if (s.startsWith("www.")) s = s.slice(4);
  return s;
}

export function renderDataTable(root, { skus = [], display = "native", fxBase = "USD", onOpen } = {}) {
  clear(root);
  const wrap = el("div", { className: "table-wrap desktop-only sku-table-wrap" });
  const table = el("table", { className: "sku-table" });
  const thead = el("thead", {}, [
    el("tr", {}, ["产品", "SKU", "品牌", "站点", "价格", "日变幅", "折扣", "可售", "采集"].map((t) => el("th", { text: t }))),
  ]);
  const tbody = el("tbody", {});
  if (!skus.length) {
    tbody.appendChild(el("tr", {}, [el("td", { colSpan: "9", className: "muted", text: "无数据" })]));
  } else {
    for (const s of skus) {
      const price = display === "base" ? s.price_base : s.price;
      const cur = display === "base" ? fxBase : s.currency;
      const compare =
        display === "base"
          ? s.compare_at_price != null && s.price
            ? s.price_base != null && s.price
              ? (s.compare_at_price / s.price) * s.price_base
              : null
            : null
          : s.compare_at_price;
      const flags = (s.anomaly_flags || []).join(",");
      const pct = formatDeltaPct(s.price, s.prev_price);
      const absTip = formatDelta(s.delta_native, s.currency);
      const open = () => onOpen && onOpen(s.variant_id);
      const tr = el(
        "tr",
        {
          className: "sku-row" + (flags ? " row-anomaly" : ""),
          tabIndex: 0,
          role: "button",
          onClick: open,
          onKeyDown: (e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              open();
            }
          },
        },
        [
          el("td", { className: "col-title" }, [
            el("span", { className: "title-text", text: s.title || s.handle || "—" }),
            flags ? el("span", { className: "pill warn", text: "异常" }) : null,
          ]),
          el("td", { className: "col-sku", text: s.sku || "—", title: s.sku || "" }),
          el("td", { className: "col-brand", text: s.brand || "—" }),
          el("td", { className: "col-site", text: siteLabel(s, skus) }),
          el("td", { className: "col-price" }, [
            el("div", { className: "price-main", text: formatMoney(price, cur) }),
            compare != null
              ? el("div", { className: "price-compare muted", text: formatMoney(compare, cur) })
              : null,
          ]),
          el("td", {
            className: "col-delta" + (s.delta_native > 0 ? " up" : s.delta_native < 0 ? " down" : ""),
            text: pct,
            title: absTip,
          }),
          el("td", { className: "col-discount", text: s.is_valid_promo ? formatDiscount(s.discount_rate) : "—" }),
          el("td", { className: "col-avail", text: s.available ? "是" : "否" }),
          el("td", { className: "col-captured", text: formatDateTime(s.captured_at) }),
        ]
      );
      tbody.appendChild(tr);
    }
  }
  table.append(thead, tbody);
  wrap.appendChild(table);
  root.appendChild(wrap);
}

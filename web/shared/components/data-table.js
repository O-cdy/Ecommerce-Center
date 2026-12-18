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

const SORTABLE = {
  price: "价格",
  delta: "日变幅",
  discount: "折扣",
  updated_at: "采集",
};

/** Cycle: desc → asc → default (updated_at desc). */
export function nextSortState(col, curSort, curOrder) {
  if (curSort !== col) return { sort: col, order: "desc" };
  if (curOrder === "desc") return { sort: col, order: "asc" };
  return { sort: "updated_at", order: "desc" };
}

function ariaSort(col, sort, order) {
  if (sort !== col) return "none";
  return order === "asc" ? "ascending" : "descending";
}

export function renderDataTable(
  root,
  { skus = [], display = "native", fxBase = "USD", sort = "updated_at", order = "desc", density = "compact", onOpen, onSort } = {}
) {
  clear(root);
  const wrap = el("div", {
    className: "table-wrap desktop-only sku-table-wrap",
    "data-density": density === "comfortable" ? "comfortable" : "compact",
  });
  const table = el("table", { className: "sku-table", id: "sku-table" });

  const heads = [
    ["产品", null],
    ["SKU", null],
    ["品牌", null],
    ["站点", null],
    ["价格", "price"],
    ["日变幅", "delta"],
    ["折扣", "discount"],
    ["状态", null],
    ["采集", "updated_at"],
  ];

  const thead = el(
    "thead",
    {},
    [
      el(
        "tr",
        {},
        heads.map(([label, col]) => {
          if (!col) return el("th", { text: label, scope: "col" });
          const as = ariaSort(col, sort, order);
          const btn = el("button", {
            type: "button",
            className: "th-sort",
            "data-sort": col,
            "aria-sort": as,
            text: label + (as === "ascending" ? " ↑" : as === "descending" ? " ↓" : ""),
            onClick: () => onSort && onSort(nextSortState(col, sort, order)),
            onKeyDown: (e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onSort && onSort(nextSortState(col, sort, order));
              }
            },
          });
          return el("th", { scope: "col", "aria-sort": as }, [btn]);
        })
      ),
    ]
  );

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

      const skuCell = el("td", { className: "col-sku" }, [
        el("span", { className: "sku-text", text: s.sku || "—", title: s.sku || "" }),
        s.sku
          ? el("button", {
              type: "button",
              className: "sku-copy",
              title: "复制 SKU",
              "aria-label": "复制 SKU",
              text: "⧉",
              onClick: (e) => {
                e.stopPropagation();
                navigator.clipboard?.writeText(s.sku).catch(() => {});
              },
            })
          : null,
      ]);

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
            el("span", { className: "title-text", text: s.title || s.handle || "—", title: s.title || "" }),
            flags ? el("span", { className: "pill warn", text: "异常" }) : null,
          ]),
          skuCell,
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
          el("td", { className: "col-avail", text: s.available ? "可售" : "缺货" }),
          el("td", { className: "col-captured", text: formatDateTime(s.captured_at) }),
        ]
      );
      tbody.appendChild(tr);
    }
  }
  table.append(thead, tbody);
  wrap.appendChild(table);
  root.appendChild(wrap);
  void SORTABLE;
}

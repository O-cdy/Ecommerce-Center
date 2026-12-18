import { clear, el } from "../dom.js";
import { formatDateTime, formatDiscount, formatDelta, formatDeltaPct, formatMoney } from "../format.js";
import { iconHtml } from "/web/vendor/oh/icons.js";

function siteLabel(s) {
  const region = (s.region || "").trim();
  if (region) return region;
  let u = (s.base_url || "").trim();
  if (!u) return "—";
  if (u.includes("://")) u = u.split("://", 2)[1];
  u = u.split("/", 1)[0].split("@").pop() || "";
  if (u.startsWith("www.")) u = u.slice(4);
  return u || "—";
}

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
    ["产品", null, "col-title"],
    ["SKU", null, "col-sku"],
    ["品牌", null, "col-brand"],
    ["站点", null, "col-site"],
    ["价格", "price", "col-price"],
    ["日变幅", "delta", "col-delta"],
    ["折扣", "discount", "col-discount"],
    ["状态", null, "col-avail"],
    ["采集", "updated_at", "col-captured"],
  ];

  const thead = el(
    "thead",
    {},
    [
      el(
        "tr",
        {},
        heads.map(([label, col, cls]) => {
          if (!col) return el("th", { text: label, scope: "col", className: cls });
          const as = ariaSort(col, sort, order);
          const btn = el("button", {
            type: "button",
            className: "th-sort",
            "data-sort": col,
            "aria-sort": as,
            onClick: () => onSort && onSort(nextSortState(col, sort, order)),
          });
          const icon =
            as === "ascending" ? "sortAsc" : as === "descending" ? "sortDesc" : "sortNeutral";
          btn.innerHTML = `<span>${label}</span>${iconHtml(icon)}`;
          return el("th", { scope: "col", "aria-sort": as, className: cls }, [btn]);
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
          ? s.compare_at_price != null && s.price && s.price_base != null
            ? (s.compare_at_price / s.price) * s.price_base
            : null
          : s.compare_at_price;
      const flags = (s.anomaly_flags || []).join(",");
      const pct = formatDeltaPct(s.price, s.prev_price);
      const absTip = formatDelta(s.delta_native, s.currency);
      const open = () => onOpen && onOpen(s.variant_id);
      const avail = Boolean(s.available);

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

      const status = el("td", { className: "col-avail" }, [
        el("span", {
          className: "status-dot " + (avail ? "ok" : "muted"),
          "aria-hidden": "true",
        }),
        el("span", { text: avail ? "可售" : "缺货" }),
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
          el("td", { className: "col-site", text: siteLabel(s) }),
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
          status,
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

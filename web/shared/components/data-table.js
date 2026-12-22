import { clear, el } from "../dom.js";
import { formatDateTime, formatDiscount, formatDelta, formatDeltaPct, formatMoney } from "../format.js";
import { anomalyBadgeText } from "../anomaly.js";
import { iconHtml } from "/web/vendor/oh/icons.js";
import { availLabel, colLabel, t } from "../board-i18n.js";

function showCopyToast(msg) {
  let t = document.getElementById("oh-toast") || document.getElementById("si-toast");
  if (!t) {
    t = el("div", { id: "oh-toast", className: "oh-toast si-toast", hidden: true });
    document.body.appendChild(t);
  }
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(showCopyToast._timer);
  showCopyToast._timer = setTimeout(() => {
    t.hidden = true;
  }, 1400);
}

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

export function nextSortState(col, curSort, curOrder, listView = "sku") {
  if (curSort !== col) return { sort: col, order: "desc" };
  if (curOrder === "desc") return { sort: col, order: "asc" };
  return { sort: "updated_at", order: "desc" };
}

function ariaSort(col, sort, order) {
  if (sort !== col) return "none";
  return order === "asc" ? "ascending" : "descending";
}

/** Amount-only (no currency), keep real decimals, drop trailing .00. */
function formatAmountOnly(cents) {
  if (cents == null || cents === "") return "—";
  const n = Number(cents) / 100;
  if (!Number.isFinite(n)) return "—";
  const frac = Math.abs(n % 1) < 1e-9 ? 0 : 2;
  return new Intl.NumberFormat("zh-CN", {
    minimumFractionDigits: frac,
    maximumFractionDigits: 2,
  }).format(n);
}

function formatMoneyTrim(cents, currency) {
  const raw = formatMoney(cents, currency);
  if (raw === "—") return raw;
  return raw.replace(/([.,]00)(?=\s*[^\d.,]|$)/, "").replace(/([.,]00)$/, "");
}

/** Single-currency range: `ZAR 6,999 – 9,999` / equal → unit price. */
export function formatMoneyRange(min, max, cur) {
  if (min == null && max == null) return "—";
  if (min == null) return formatMoneyTrim(max, cur);
  if (max == null || Number(min) === Number(max)) return formatMoneyTrim(min, cur);
  return `${formatMoneyTrim(min, cur)} – ${formatAmountOnly(max)}`;
}

/** `16%` or `13–16%` — never truncate with ellipsis. */
export function formatDiscountRange(min, max) {
  if (max == null && min == null) return "—";
  if (max == null) return formatDiscount(min);
  if (min == null || Number(min) === Number(max)) return formatDiscount(max);
  const a = Math.round(Number(min) * 100);
  const b = Math.round(Number(max) * 100);
  if (!Number.isFinite(a) || !Number.isFinite(b)) return formatDiscount(max);
  return `${a}–${b}%`;
}

function capturedCell(row) {
  const kids = [el("div", { className: "captured-time", text: formatDateTime(row.captured_at) })];
  if (row && row.stale) {
    kids.push(el("span", { className: "pill warn stale-badge", text: t("非今日", "Not today") }));
  }
  return el("td", { className: "col-captured" }, kids);
}

function titleCell(s) {
  const title = s.product_title || s.title || s.handle || "—";
  const label = s.variant_label || "";
  const flags = s.anomaly_flags || [];
  const badge = anomalyBadgeText(flags);
  const main = el("div", { className: "title-main-row" }, [
    el("span", { className: "title-text", text: title, title }),
    badge ? el("span", { className: "pill warn", text: badge }) : null,
  ]);
  const kids = [main];
  if (label) {
    kids.push(el("div", { className: "variant-label", text: label, title: label }));
  }
  return el("td", { className: "col-title" }, kids);
}

function sortHead(label, col, cls, sort, order, listView, onSort) {
  if (!col) return el("th", { text: label, scope: "col", className: cls });
  const as = ariaSort(col, sort, order);
  const btn = el("button", {
    type: "button",
    className: "th-sort",
    "data-sort": col,
    "aria-sort": as,
    onClick: () => onSort && onSort(nextSortState(col, sort, order, listView)),
  });
  const icon = as === "ascending" ? "sortAsc" : as === "descending" ? "sortDesc" : "sortNeutral";
  btn.innerHTML = `<span>${label}</span>${iconHtml(icon)}`;
  return el("th", { scope: "col", "aria-sort": as, className: cls }, [btn]);
}

export function renderDataTable(
  root,
  {
    skus = [],
    products = [],
    listView = "sku",
    display = "native",
    fxBase = "USD",
    sort = "updated_at",
    order = "desc",
    density = "compact",
    expanded = {},
    children = {},
    loadingProductId = "",
    onOpen,
    onSort,
    onToggleProduct,
    onOpenProduct,
  } = {}
) {
  clear(root);
  const wrap = el("div", {
    className: "table-wrap desktop-only sku-table-wrap",
    "data-density": density === "comfortable" ? "comfortable" : "compact",
    "data-list-view": listView === "product" ? "product" : "sku",
  });
  const table = el("table", { className: "sku-table", id: "sku-table" });

  if (listView === "product") {
    const heads = [
      [colLabel("product"), null, "col-title"],
      [colLabel("sku"), "variant_count", "col-sku"],
      [colLabel("brand"), null, "col-brand"],
      [colLabel("site"), null, "col-site"],
      [colLabel("price"), "price_min", "col-price"],
      [colLabel("discount"), "discount_max", "col-discount"],
      [colLabel("avail"), null, "col-avail"],
      [colLabel("captured"), "updated_at", "col-captured"],
    ];
    const colgroup = el(
      "colgroup",
      {},
      heads.map(([, , cls]) => el("col", { className: cls }))
    );
    const thead = el(
      "thead",
      {},
      [el("tr", {}, heads.map(([label, col, cls]) => sortHead(label, col, cls, sort, order, "product", onSort)))]
    );
    const tbody = el("tbody", {});
    if (!products.length) {
      tbody.appendChild(el("tr", {}, [el("td", { colSpan: "8", className: "muted", text: t("无数据", "No data") })]));
    } else {
      for (const p of products) {
        const vc = Number(p.variant_count || 0);
        const canExpand = vc > 1;
        const isOpen = Boolean(expanded[p.product_id]);
        const price =
          display === "base"
            ? formatMoneyRange(p.price_min_base, p.price_max_base, fxBase)
            : formatMoneyRange(p.price_min, p.price_max, p.currency);
        const disc = formatDiscountRange(p.discount_min, p.discount_max);
        const availN = Number(p.available_count || 0);
        const oosN = Number(p.oos_count || 0);
        let status;
        if (vc <= 1) {
          status = `● ${availLabel(availN > 0)}`;
        } else if (oosN <= 0) {
          status = t(`全可售 (${vc})`, `All in stock (${vc})`);
        } else if (availN <= 0) {
          status = t(`全缺货 (${vc})`, `All out of stock (${vc})`);
        } else {
          status = t(`${availN}/${vc} 可售`, `${availN}/${vc} in stock`);
        }
        const skuSpec =
          vc <= 1 ? p.sample_sku || "—" : `${vc} SKUs`;

        const titleMain = [];
        if (canExpand) {
          titleMain.push(
            el("button", {
              type: "button",
              className: "row-expand",
              "aria-expanded": String(isOpen),
              "aria-label": isOpen ? "折叠规格" : "展开规格",
              text: isOpen ? "▾" : "▸",
              onClick: (e) => {
                e.stopPropagation();
                onToggleProduct && onToggleProduct(p.product_id);
              },
            })
          );
        } else {
          titleMain.push(el("span", { className: "row-expand-spacer", text: "" }));
        }
        titleMain.push(
          el("span", {
            className: "title-text",
            text: p.product_title || "—",
            title: p.product_title || "",
          })
        );
        if (vc > 1) {
          titleMain.push(el("span", { className: "pill spec-pill", text: `${vc} 个规格` }));
        }

        const titleKids = [el("div", { className: "title-main-row" }, titleMain)];
        // Single-SKU: keep product col clean (SKU lives in col-sku). Multi: optional label omitted on parent.

        const openParent = () => {
          if (vc === 1 && p.sample_variant_id) onOpen && onOpen(p.sample_variant_id);
          else if (canExpand) onToggleProduct && onToggleProduct(p.product_id);
          else if (p.sample_variant_id) onOpen && onOpen(p.sample_variant_id);
        };

        tbody.appendChild(
          el(
            "tr",
            {
              className: "sku-row product-row" + (isOpen ? " is-expanded" : ""),
              tabIndex: 0,
              role: "button",
              onClick: openParent,
              onKeyDown: (e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  openParent();
                }
              },
            },
            [
              el("td", { className: "col-title product-title-cell" }, titleKids),
              el("td", {
                className: "col-sku",
                title: skuSpec,
              }, [el("span", { className: "sku-text", text: skuSpec })]),
              el("td", { className: "col-brand", text: p.brand || "—" }),
              el("td", { className: "col-site", text: p.region || "—" }),
              el("td", { className: "col-price" }, [el("div", { className: "price-main", text: price })]),
              el("td", { className: "col-discount", text: disc }),
              el("td", { className: "col-avail", text: status }),
              capturedCell(p),
            ]
          )
        );

        if (isOpen) {
          if (loadingProductId === p.product_id && !(children[p.product_id] || []).length) {
            tbody.appendChild(
              el("tr", { className: "child-row" }, [
                el("td", { colSpan: "8", className: "muted", text: "加载规格…" }),
              ])
            );
          } else {
            const kids = children[p.product_id] || [];
            const shown = kids.slice(0, 15);
            for (const s of shown) {
              tbody.appendChild(renderSkuChildRow(s, display, fxBase, onOpen));
            }
            const remain = Math.max(0, vc - shown.length);
            if (remain > 0) {
              tbody.appendChild(
                el("tr", { className: "child-row fold-row" }, [
                  el("td", { colSpan: "8" }, [
                    el("button", {
                      type: "button",
                      className: "linkish",
                      text: `剩余 ${remain} 个规格已折叠 · 在抽屉中查看全部`,
                      onClick: (e) => {
                        e.stopPropagation();
                        onOpenProduct && onOpenProduct(p);
                      },
                    }),
                  ]),
                ])
              );
            }
          }
        }
      }
    }
    table.append(colgroup, thead, tbody);
    wrap.appendChild(table);
    root.appendChild(wrap);
    return;
  }

  // --- SKU flat ---
  const heads = [
    [colLabel("product"), null, "col-title"],
    ["SKU", null, "col-sku"],
    [colLabel("brand"), null, "col-brand"],
    [colLabel("site"), null, "col-site"],
    [colLabel("price"), "price", "col-price"],
    [colLabel("delta"), "delta", "col-delta"],
    [colLabel("discount"), "discount", "col-discount"],
    [colLabel("avail"), null, "col-avail"],
    [colLabel("captured"), "updated_at", "col-captured"],
  ];
  const colgroup = el(
    "colgroup",
    {},
    heads.map(([, , cls]) => el("col", { className: cls }))
  );

  const thead = el(
    "thead",
    {},
    [el("tr", {}, heads.map(([label, col, cls]) => sortHead(label, col, cls, sort, order, "sku", onSort)))]
  );

  const tbody = el("tbody", {});
  if (!skus.length) {
    tbody.appendChild(el("tr", {}, [el("td", { colSpan: "9", className: "muted", text: t("无数据", "No data") })]));
  } else {
    for (const s of skus) {
      tbody.appendChild(renderSkuFlatRow(s, display, fxBase, onOpen));
    }
  }
  table.append(colgroup, thead, tbody);
  wrap.appendChild(table);
  root.appendChild(wrap);
}

function renderSkuFlatRow(s, display, fxBase, onOpen) {
  const price = display === "base" ? s.price_base : s.price;
  const cur = display === "base" ? fxBase : s.currency;
  const compareRaw =
    display === "base"
      ? s.compare_at_price != null && s.price && s.price_base != null
        ? (s.compare_at_price / s.price) * s.price_base
        : null
      : s.compare_at_price;
  const priceNum = price != null ? Number(price) : null;
  const compare =
    compareRaw != null && priceNum != null && Number(compareRaw) > priceNum ? compareRaw : null;
  const flags = s.anomaly_flags || [];
  const pct = formatDeltaPct(s.price, s.prev_price);
  const absTip = formatDelta(s.delta_native, s.currency);
  const open = () => onOpen && onOpen(s.variant_id);
  const avail = Boolean(s.available);

  return el(
    "tr",
    {
      className: "sku-row" + (flags.length ? " row-anomaly" : ""),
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
      titleCell({ ...s, anomaly_flags: flags }),
      el("td", { className: "col-sku" }, [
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
                showCopyToast("已复制 SKU");
              },
            })
          : null,
      ]),
      el("td", { className: "col-brand", text: s.brand || "—" }),
      el("td", { className: "col-site", text: siteLabel(s) }),
      el("td", { className: "col-price" }, [
        el("div", { className: "price-main", text: formatMoneyTrim(price, cur) }),
        compare != null
          ? el("div", { className: "price-compare", text: formatMoneyTrim(compare, cur) })
          : null,
      ]),
      el("td", {
        className: "col-delta" + (s.delta_native > 0 ? " up" : s.delta_native < 0 ? " down" : ""),
        text: pct,
        title: absTip,
      }),
      el("td", { className: "col-discount", text: s.is_valid_promo ? formatDiscount(s.discount_rate) : "—" }),
      el("td", { className: "col-avail" }, [
        el("span", { className: "status-dot " + (avail ? "ok" : "muted"), "aria-hidden": "true" }),
        el("span", { text: availLabel(avail) }),
      ]),
      capturedCell(s),
    ]
  );
}

/** Expand-row product-col text: never empty (empty variant_label = Default Title / title-collapsed). */
function childProductLabel(s) {
  const vl = String(s.variant_label || "").trim();
  if (vl) return vl;
  const title = String(s.product_title || s.title || "").trim();
  const sku = String(s.sku || "").trim();
  if (title && sku) return `${title}（${sku}）`;
  if (title) return title;
  if (sku) return `默认规格 · ${sku}`;
  return String(s.variant_id || "默认规格");
}

function renderSkuChildRow(s, display, fxBase, onOpen) {
  const price = display === "base" ? s.price_base : s.price;
  const cur = display === "base" ? fxBase : s.currency;
  const open = () => onOpen && onOpen(s.variant_id);
  const label = childProductLabel(s);
  return el(
    "tr",
    {
      className: "sku-row child-row",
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
      el("td", { className: "col-title child-title" }, [
        el("div", { className: "child-title-inner" }, [
          el("span", { className: "tree-guide", "aria-hidden": "true" }),
          el("span", {
            className: "child-label",
            text: label,
            title: label,
          }),
        ]),
      ]),
      el("td", { className: "col-sku" }, [
        el("span", { className: "sku-text", text: s.sku || "—", title: s.sku || "" }),
      ]),
      el("td", { className: "col-brand", text: s.brand || "—" }),
      el("td", { className: "col-site", text: siteLabel(s) }),
      el("td", { className: "col-price" }, [
        el("div", { className: "price-main", text: formatMoneyTrim(price, cur) }),
      ]),
      el("td", {
        className: "col-discount",
        text: s.is_valid_promo ? formatDiscount(s.discount_rate) : "—",
      }),
      el("td", { className: "col-avail" }, [
        el("span", {
          className: "status-dot " + (s.available ? "ok" : "muted"),
          "aria-hidden": "true",
        }),
        el("span", { text: availLabel(s.available) }),
      ]),
      capturedCell(s),
    ]
  );
}

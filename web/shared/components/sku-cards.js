import { clear, el } from "../dom.js";
import { formatDeltaPct, formatDiscount, formatMoney } from "../format.js";
import { availLabel, t } from "../board-i18n.js";

export function renderSkuCards(
  root,
  { skus = [], products = [], listView = "sku", display = "native", fxBase = "USD", onOpen } = {}
) {
  clear(root);
  root.className = "sku-cards";

  if (listView === "product") {
    if (!products.length) {
      root.appendChild(el("div", { className: "muted", text: t("无数据", "No data") }));
      return;
    }
    for (const p of products) {
      const price =
        display === "base"
          ? rangeMoney(p.price_min_base, p.price_max_base, fxBase)
          : rangeMoney(p.price_min, p.price_max, p.currency);
      const sub = [
        p.region || "",
        p.brand || "",
        t(`${p.variant_count || 0} 规格`, `${p.variant_count || 0} variants`),
        t(`${p.available_count || 0} 可售`, `${p.available_count || 0} in stock`),
        p.sample_sku || "",
        p.stale ? t("非今日", "Not today") : "",
      ]
        .filter(Boolean)
        .join(" · ");
      const openId = p.sample_variant_id;
      root.appendChild(
        el(
          "button",
          {
            type: "button",
            className: "sku-card",
            onClick: () => openId && onOpen && onOpen(openId),
          },
          [
            el("div", { className: "row" }, [
              el("div", { className: "title", text: p.product_title || "—" }),
              el("div", { className: "price", text: price }),
            ]),
            p.sample_variant_label
              ? el("div", { className: "muted", text: p.sample_variant_label })
              : null,
            el("div", { className: "muted", text: sub }),
          ]
        )
      );
    }
    return;
  }

  if (!skus.length) {
    root.appendChild(el("div", { className: "muted", text: t("无数据", "No data") }));
    return;
  }
  for (const s of skus) {
    const price = display === "base" ? s.price_base : s.price;
    const cur = display === "base" ? fxBase : s.currency;
    const site = [s.region, s.brand].filter(Boolean).join(" · ") || s.site_id || "";
    const disc = s.is_valid_promo ? formatDiscount(s.discount_rate) : "";
    const pct = formatDeltaPct(s.price, s.prev_price);
    const sub = [site, s.sku || "", availLabel(s.available), disc ? t(`折扣 ${disc}`, `Discount ${disc}`) : "", pct !== "—" ? t(`变幅 ${pct}`, `Change ${pct}`) : "", s.stale ? t("非今日", "Not today") : ""]
      .filter(Boolean)
      .join(" · ");
    root.appendChild(
      el(
        "button",
        { type: "button", className: "sku-card", onClick: () => onOpen && onOpen(s.variant_id) },
        [
          el("div", { className: "row" }, [
            el("div", { className: "title", text: s.title || s.handle || "—" }),
            el("div", { className: "price", text: formatMoney(price, cur) }),
          ]),
          s.variant_label ? el("div", { className: "muted", text: s.variant_label }) : null,
          el("div", { className: "muted", text: sub }),
        ]
      )
    );
  }
}

function rangeMoney(min, max, cur) {
  if (min == null && max == null) return "—";
  if (min == null) return formatMoney(max, cur);
  if (max == null || min === max) return formatMoney(min, cur);
  return `${formatMoney(min, cur)} – ${formatMoney(max, cur)}`;
}

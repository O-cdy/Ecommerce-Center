import { clear, el } from "../dom.js";
import { formatDeltaPct, formatDiscount, formatMoney } from "../format.js";

export function renderSkuCards(root, { skus = [], display = "native", fxBase = "USD", onOpen } = {}) {
  clear(root);
  root.className = "sku-cards";
  if (!skus.length) {
    root.appendChild(el("div", { className: "muted", text: "无数据" }));
    return;
  }
  for (const s of skus) {
    const price = display === "base" ? s.price_base : s.price;
    const cur = display === "base" ? fxBase : s.currency;
    const site = [s.region, s.brand].filter(Boolean).join(" · ") || s.site_id || "";
    const disc = s.is_valid_promo ? formatDiscount(s.discount_rate) : "";
    const pct = formatDeltaPct(s.price, s.prev_price);
    const sub = [site, s.sku || "", s.available ? "可售" : "缺货", disc ? `折扣 ${disc}` : "", pct !== "—" ? `变幅 ${pct}` : ""]
      .filter(Boolean)
      .join(" · ");
    const card = el(
      "button",
      { type: "button", className: "sku-card", onClick: () => onOpen && onOpen(s.variant_id) },
      [
        el("div", { className: "row" }, [
          el("div", { className: "title", text: s.title || s.handle || "—" }),
          el("div", { className: "price", text: formatMoney(price, cur) }),
        ]),
        el("div", { className: "muted", text: sub }),
      ]
    );
    root.appendChild(card);
  }
}

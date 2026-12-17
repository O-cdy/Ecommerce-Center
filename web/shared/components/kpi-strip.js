import { clear, el } from "../dom.js";
import { formatMoney } from "../format.js";

const CARDS = [
  { key: "down", label: "降价" },
  { key: "up", label: "涨价" },
  { key: "promo", label: "促销" },
  { key: "oos", label: "缺货" },
  { key: "new", label: "新品" },
];

export function renderKpiStrip(root, { kpi = {}, active = "", onSelect, fxBase = "USD", excluded = 0 } = {}) {
  clear(root);
  const strip = el("div", { className: "kpi-strip", role: "list" });
  for (const c of CARDS) {
    const pressed = active === c.key;
    strip.appendChild(
      el(
        "button",
        {
          type: "button",
          className: "kpi-card" + (pressed ? " active" : ""),
          role: "listitem",
          "aria-pressed": pressed,
          onClick: () => onSelect && onSelect(pressed ? "" : c.key),
        },
        [el("div", { className: "kpi-label", text: c.label }), el("div", { className: "kpi-value", text: String(kpi[c.key] ?? 0) })]
      )
    );
  }
  strip.appendChild(
    el("div", { className: "kpi-card meta" }, [
      el("div", { className: "kpi-label", text: `均价(${fxBase})` }),
      el("div", { className: "kpi-value", text: formatMoney(kpi.avg_price_base, fxBase) }),
    ])
  );
  if (excluded > 0) {
    strip.appendChild(el("div", { className: "kpi-badge", text: `已剔除异常价 ${excluded}` }));
  }
  root.appendChild(strip);
}

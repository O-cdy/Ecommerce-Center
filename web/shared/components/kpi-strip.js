import { clear, el } from "../dom.js";
import { formatMoney } from "../format.js";

const CARDS = [
  { key: "down", label: "降价", tone: "down" },
  { key: "up", label: "涨价", tone: "up" },
  { key: "promo", label: "促销", tone: "promo" },
  { key: "oos", label: "缺货", tone: "oos" },
  { key: "new", label: "新品", tone: "new" },
];

export function renderKpiStrip(root, { kpi = {}, active = "", onSelect, fxBase = "USD", excluded = 0 } = {}) {
  clear(root);
  const strip = el("div", { className: "kpi-strip", role: "list", id: "kpi-strip-row" });
  for (const c of CARDS) {
    const pressed = active === c.key;
    strip.appendChild(
      el(
        "button",
        {
          type: "button",
          className: `kpi-card kpi-${c.tone}` + (pressed ? " active" : ""),
          role: "listitem",
          "data-kpi": c.key,
          "aria-pressed": pressed,
          onClick: () => onSelect && onSelect(pressed ? "" : c.key),
        },
        [
          el("div", { className: "kpi-label", text: c.label }),
          el("div", { className: "kpi-value", text: String(kpi[c.key] ?? 0) }),
        ]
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

import { clear, el } from "../dom.js";
import { formatMoney } from "../format.js";
import { iconHtml } from "/web/vendor/oh/icons.js";
import { ensureInsightPopover, closeInsightPopover } from "./insight-strip.js";

const CARDS = [
  { key: "down", label: "降价", tone: "down" },
  { key: "up", label: "涨价", tone: "up" },
  { key: "promo", label: "促销", tone: "promo" },
  { key: "oos", label: "缺货", tone: "oos" },
  { key: "new", label: "新品", tone: "new" },
];

/**
 * Full-width KPI row with insight trigger on the right (same line, no wrap).
 */
export function renderKpiStrip(
  root,
  {
    kpi = {},
    active = "",
    onSelect,
    fxBase = "USD",
    excluded = 0,
    insight = {},
    insightOpen = false,
    insightTitle = "当前筛选异动",
    onInsightToggle,
    onOpenVariant,
  } = {}
) {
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

  const avgChildren = [
    el("div", { className: "kpi-label", text: `均价(${fxBase})` }),
    el("div", { className: "kpi-value", text: formatMoney(kpi.avg_price_base, fxBase) }),
  ];
  if (excluded > 0) {
    avgChildren.push(el("div", { className: "kpi-excluded", text: `剔除异常 ${excluded}` }));
  }
  strip.appendChild(el("div", { className: "kpi-card meta", role: "listitem" }, avgChildren));

  const events = insight.events || [];
  const total = events.length;
  const insightBtn = el("button", {
    type: "button",
    className: "insight-trigger" + (total ? "" : " is-empty"),
    id: "insight-trigger",
    "aria-expanded": String(Boolean(insightOpen)),
    "aria-haspopup": "dialog",
    title: total ? `窗口内异动 ${total} 条` : "暂无异动",
    onClick: () => onInsightToggle && onInsightToggle(!insightOpen),
  });
  insightBtn.innerHTML = `${iconHtml("bell")}<span>${total} 条异动</span><span class="insight-caret" aria-hidden="true">▾</span>`;
  strip.appendChild(insightBtn);

  root.appendChild(strip);
  root.classList.add("kpi-strip-scroll-hint");

  ensureInsightPopover({
    open: insightOpen,
    insight,
    title: insightTitle,
    onToggle: onInsightToggle,
    onOpenVariant: (id) => {
      closeInsightPopover();
      onInsightToggle && onInsightToggle(false);
      onOpenVariant && onOpenVariant(id);
    },
  });
}

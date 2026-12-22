import { clear, el } from "../dom.js";
import { formatMoney } from "../format.js";
import { iconHtml } from "/web/vendor/oh/icons.js";
import { ensureInsightPopover, closeInsightPopover } from "./insight-strip.js";
import { kpiLabel, t } from "../board-i18n.js";

const CARDS = [
  { key: "down", tone: "down" },
  { key: "up", tone: "up" },
  { key: "promo", tone: "promo" },
  { key: "oos", tone: "oos" },
  { key: "new", tone: "new" },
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
          el("div", { className: "kpi-label", text: kpiLabel(c.key) }),
          el("div", { className: "kpi-value", text: String(kpi[c.key] ?? 0) }),
        ]
      )
    );
  }

  const avgChildren = [
    el("div", { className: "kpi-label", text: t(`均价(${fxBase})`, `Avg (${fxBase})`) }),
    el("div", { className: "kpi-value", text: formatMoney(kpi.avg_price_base, fxBase) }),
  ];
  if (excluded > 0) {
    avgChildren.push(el("div", { className: "kpi-excluded", text: t(`剔除异常 ${excluded}`, `${excluded} anomalies excluded`) }));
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
    title: total ? t(`窗口内异动 ${total} 条`, `${total} changes in window`) : t("暂无异动", "No changes"),
    onClick: () => onInsightToggle && onInsightToggle(!insightOpen),
  });
  insightBtn.innerHTML = `${iconHtml("bell")}<span>${t(`${total} 条异动`, `${total} changes`)}</span><span class="insight-caret" aria-hidden="true">▾</span>`;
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

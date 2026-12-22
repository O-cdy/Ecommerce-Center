import { clear, el } from "../dom.js";
import { eventCode, eventLabel, t } from "../board-i18n.js";

function weight(e) {
  const code = eventCode(e.event_type);
  if (code === "price_down") return 3;
  if (code === "price_up") return 2;
  return 1;
}

function ensurePopoverNode() {
  let pop = document.getElementById("insight-popover");
  if (pop) return pop;
  pop = el("div", {
    id: "insight-popover",
    className: "insight-popover",
    role: "dialog",
    "aria-label": t("异动", "Changes"),
    hidden: true,
  });
  document.body.appendChild(pop);
  return pop;
}

export function closeInsightPopover() {
  const pop = document.getElementById("insight-popover");
  if (pop) pop.hidden = true;
  document.getElementById("insight-trigger")?.setAttribute("aria-expanded", "false");
}

/**
 * Body-level fixed popover only (trigger lives inside KPI strip).
 */
export function ensureInsightPopover({
  open = false,
  insight = {},
  title = "异动",
  onToggle,
  onOpenVariant,
} = {}) {
  const events = insight.events || [];
  const total = events.length;
  const show = [...events].sort((a, b) => weight(b) - weight(a)).slice(0, 8);
  const pop = ensurePopoverNode();
  pop.hidden = !open;
  clear(pop);

  const head = el("div", { className: "insight-pop-head" }, [
    el("strong", { text: title }),
    el("button", {
      type: "button",
      className: "icon-btn",
      id: "insight-close",
      "aria-label": t("关闭", "Close"),
      text: "×",
      onClick: () => onToggle && onToggle(false),
    }),
  ]);
  pop.appendChild(head);

  if (!total) {
    pop.appendChild(el("div", { className: "muted insight-empty", text: t("暂无异动", "No changes") }));
  } else {
    const list = el("ul", { className: "insight-list" });
    for (const e of show) {
      list.appendChild(
        el("li", { className: "insight-li" }, [
          el("button", {
            type: "button",
            className: "linkish",
            text: `${eventLabel(e.event_type)} · ${e.brand || ""} · ${e.title || e.variant_id || ""}`,
            onClick: () => e.variant_id && onOpenVariant && onOpenVariant(e.variant_id),
          }),
        ])
      );
    }
    pop.appendChild(list);
    pop.appendChild(
      el("div", {
        className: "muted insight-foot",
        text: t(`展示前 ${show.length} 条 / 共 ${total} 条`, `Showing ${show.length} of ${total}`),
      })
    );
  }

  if (open) {
    const trigger = document.getElementById("insight-trigger");
    const onDoc = (ev) => {
      if (pop.contains(ev.target) || (trigger && trigger.contains(ev.target))) return;
      onToggle && onToggle(false);
    };
    const onKey = (ev) => {
      if (ev.key === "Escape") onToggle && onToggle(false);
    };
    setTimeout(() => {
      document.addEventListener("click", onDoc, { once: true });
      document.addEventListener("keydown", onKey, { once: true });
    }, 0);
  }
}

/** @deprecated KPI strip owns the trigger; kept for import compatibility. */
export function renderInsightStrip() {}

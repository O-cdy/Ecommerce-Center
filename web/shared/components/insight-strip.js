import { clear, el } from "../dom.js";

function weight(e) {
  if (e.event_type === "降价") return 3;
  if (e.event_type === "涨价") return 2;
  return 1;
}

function ensurePopover() {
  let pop = document.getElementById("insight-popover");
  if (pop) return pop;
  pop = el("div", {
    id: "insight-popover",
    className: "insight-popover",
    role: "dialog",
    "aria-label": "异动",
    hidden: true,
  });
  document.body.appendChild(pop);
  return pop;
}

function closePopover() {
  const pop = document.getElementById("insight-popover");
  if (pop) pop.hidden = true;
  document.getElementById("insight-trigger")?.setAttribute("aria-expanded", "false");
}

/**
 * Insight as a compact trigger + fixed body popover (not clipped by overflow:hidden panes).
 */
export function renderInsightStrip(
  root,
  { insight = {}, open = false, title = "异动", onToggle, onOpenVariant } = {}
) {
  clear(root);
  const events = insight.events || [];
  const total = events.length;
  const show = [...events].sort((a, b) => weight(b) - weight(a)).slice(0, 8);

  const trigger = el("button", {
    type: "button",
    className: "insight-trigger" + (total ? "" : " is-empty"),
    id: "insight-trigger",
    "aria-expanded": String(Boolean(open)),
    "aria-haspopup": "dialog",
    disabled: false,
    text: total ? `${total} 条异动` : "0 条异动",
    title: total ? `窗口内异动 ${total} 条` : "暂无异动",
    onClick: () => onToggle && onToggle(!open),
  });
  root.appendChild(trigger);

  const pop = ensurePopover();
  pop.hidden = !open;
  clear(pop);

  const head = el("div", { className: "insight-pop-head" }, [
    el("strong", { text: title }),
    el("button", {
      type: "button",
      className: "icon-btn",
      id: "insight-close",
      "aria-label": "关闭",
      text: "×",
      onClick: () => onToggle && onToggle(false),
    }),
  ]);
  pop.appendChild(head);

  if (!total) {
    pop.appendChild(el("div", { className: "muted insight-empty", text: "暂无异动" }));
  } else {
    const list = el("ul", { className: "insight-list" });
    for (const e of show) {
      list.appendChild(
        el("li", { className: "insight-li" }, [
          el("button", {
            type: "button",
            className: "linkish",
            text: `${e.event_type || ""} · ${e.brand || ""} · ${e.title || e.variant_id || ""}`,
            onClick: () => {
              if (e.variant_id && onOpenVariant) onOpenVariant(e.variant_id);
              closePopover();
              onToggle && onToggle(false);
            },
          }),
        ])
      );
    }
    pop.appendChild(list);
    pop.appendChild(
      el("div", {
        className: "muted insight-foot",
        text: `展示前 ${show.length} 条 / 共 ${total} 条`,
      })
    );
  }

  // One-shot outside / ESC handlers while open
  if (open) {
    const onDoc = (ev) => {
      if (pop.contains(ev.target) || trigger.contains(ev.target)) return;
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

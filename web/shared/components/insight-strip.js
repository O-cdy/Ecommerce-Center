import { clear, el } from "../dom.js";

function summarize(events) {
  const counts = {};
  for (const e of events || []) {
    const t = e.event_type || "变更";
    counts[t] = (counts[t] || 0) + 1;
  }
  const parts = Object.entries(counts)
    .sort((a, b) => b[1] - a[1])
    .map(([t, n]) => `${t} ${n}`);
  return parts.length ? parts.join(" · ") : "窗口内暂无事件";
}

function weight(e) {
  if (e.event_type === "降价") return 3;
  if (e.event_type === "涨价") return 2;
  return 1;
}

export function renderInsightStrip(
  root,
  { insight = {}, collapsed = true, title = "Insight", onToggle, onOpenVariant } = {}
) {
  clear(root);
  const events = insight.events || [];
  const top = [...events].sort((a, b) => weight(b) - weight(a)).slice(0, 2);
  const summaryBits = [summarize(events)];
  for (const e of top) {
    const bit = `${e.event_type || ""} ${e.brand || ""}`.trim();
    if (bit) summaryBits.push(bit);
  }

  const head = el("div", { className: "insight-head insight-summary" }, [
    el("div", { className: "insight-summary-text" }, [
      el("strong", { text: title }),
      el("span", { className: "muted insight-summary-line", text: " · " + summaryBits.slice(0, 3).join(" · ") }),
    ]),
    el("button", {
      type: "button",
      className: "btn wide",
      text: collapsed ? "展开" : "收起",
      onClick: () => onToggle && onToggle(!collapsed),
    }),
  ]);
  root.appendChild(head);
  if (collapsed) return;

  const body = el("div", { className: "insight-body" });
  if (!events.length) {
    body.appendChild(el("div", { className: "muted", text: "窗口内暂无事件" }));
  } else {
    const list = el("ul", { className: "insight-list" });
    for (const e of events.slice(0, 8)) {
      const li = el("li", { className: "insight-li" }, [
        el("span", { className: "insight-bullet", text: "•", "aria-hidden": "true" }),
        el("button", {
          type: "button",
          className: "linkish",
          text: `${e.event_type || ""} · ${e.brand || ""} · ${e.title || e.variant_id || ""}`,
          onClick: () => e.variant_id && onOpenVariant && onOpenVariant(e.variant_id),
        }),
      ]);
      list.appendChild(li);
    }
    body.appendChild(list);
  }
  const drops = insight.brand_drops || [];
  if (drops.length) {
    body.appendChild(
      el("div", { className: "muted", text: "品牌降价: " + drops.map((d) => `${d.brand}×${d.count}`).join(" · ") })
    );
  }
  root.appendChild(body);
}

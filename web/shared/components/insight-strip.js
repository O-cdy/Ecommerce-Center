import { clear, el } from "../dom.js";

export function renderInsightStrip(root, { insight = {}, collapsed = false, onToggle, onOpenVariant } = {}) {
  clear(root);
  const head = el("div", { className: "insight-head" }, [
    el("strong", { text: "Insight" }),
    el("button", {
      type: "button",
      className: "btn wide",
      text: collapsed ? "展开" : "折叠",
      onClick: () => onToggle && onToggle(!collapsed),
    }),
  ]);
  root.appendChild(head);
  if (collapsed) return;
  const body = el("div", { className: "insight-body" });
  const events = insight.events || [];
  if (!events.length) {
    body.appendChild(el("div", { className: "muted", text: "窗口内暂无事件" }));
  } else {
    const list = el("ul", { className: "insight-list" });
    for (const e of events.slice(0, 8)) {
      const li = el("li", {}, [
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

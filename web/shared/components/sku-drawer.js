import { clear, el } from "../dom.js";
import { formatMoney } from "../format.js";
import { renderPriceChart } from "./price-chart.js";

export function renderSkuDrawer(root, { open, detail, display = "native", onClose, onWindow } = {}) {
  clear(root);
  root.className = "sku-drawer" + (open ? " open" : "");
  root.hidden = !open;
  if (!open || !detail) return;
  const latest = detail.latest || {};
  const fx = detail.fx_meta || {};
  const head = el("div", { className: "drawer-head" }, [
    el("strong", { text: latest.title || latest.handle || "SKU" }),
    el("button", { type: "button", className: "icon-btn", text: "×", onClick: onClose }),
  ]);
  const meta = el("div", { className: "muted" }, [
    textLine(`${latest.brand || ""} · ${latest.sku || ""} · ${latest.currency || ""}`),
    textLine(`到手 ${formatMoney(display === "base" ? latest.price_base : latest.price, display === "base" ? fx.base : latest.currency)}`),
  ]);
  if ((latest.anomaly_flags || []).length) {
    meta.appendChild(el("span", { className: "pill warn", text: latest.anomaly_flags.join(",") }));
  }
  const win = el("div", { className: "chrome-seg" }, [
    ...["7", "30", "90", "all"].map((w) =>
      el("button", {
        type: "button",
        className: "btn wide",
        text: w === "all" ? "全部" : w + "天",
        "aria-pressed": String(detail.window || "30") === w,
        onClick: () => onWindow && onWindow(w),
      })
    ),
  ]);
  const chartHost = el("div", { className: "chart-host" });
  const cross = el("div", { className: "cross-site" });
  cross.appendChild(el("strong", { text: "跨站" }));
  const cs = detail.cross_site || [];
  if (!cs.length) cross.appendChild(el("div", { className: "muted", text: "无匹配" }));
  else {
    for (const c of cs) {
      cross.appendChild(
        el("div", {
          className: "muted",
          text: `${c.brand || ""} · ${c.match_by} · ${formatMoney(c.price, c.currency)}`,
        })
      );
    }
  }
  const events = el("div", { className: "drawer-events" });
  events.appendChild(el("strong", { text: "事件" }));
  for (const e of (detail.events || []).slice(0, 12)) {
    events.appendChild(el("div", { className: "muted", text: `${(e.captured_at || "").slice(0, 19)} ${e.event_type} ${e.detail || ""}` }));
  }
  root.append(head, meta, win, chartHost, cross, events);
  renderPriceChart(chartHost, {
    daily: detail.daily || [],
    display,
    currency: latest.currency || "USD",
    base: fx.base || "USD",
  });
}

function textLine(t) {
  return el("div", { text: t });
}

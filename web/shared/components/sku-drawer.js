import { clear, el } from "../dom.js";
import { formatDateTime, formatMoney } from "../format.js";
import { renderPriceChart } from "./price-chart.js";

export function renderSkuDrawer(
  root,
  {
    open,
    detail,
    display = "native",
    position = null,
    onClose,
    onWindow,
    onPrev,
    onNext,
  } = {}
) {
  clear(root);
  root.className = "sku-drawer" + (open ? " open" : "");
  root.hidden = !open;
  if (!open || !detail) return;
  const latest = detail.latest || {};
  const fx = detail.fx_meta || {};
  const idx = position && position.index != null ? position.index : null;
  const total = position && position.total != null ? position.total : null;
  const canPrev = position ? Boolean(position.hasPrev) : false;
  const canNext = position ? Boolean(position.hasNext) : false;

  const nav = el("div", { className: "drawer-nav" }, [
    el("button", {
      type: "button",
      id: "drawer-prev",
      className: "btn wide",
      text: "上一条",
      disabled: !canPrev,
      onClick: () => canPrev && onPrev && onPrev(),
    }),
    el("span", {
      id: "drawer-pos",
      className: "muted",
      text: idx != null && total != null ? `第 ${idx + 1} / 共 ${total} 条` : "—",
    }),
    el("button", {
      type: "button",
      id: "drawer-next",
      className: "btn wide",
      text: "下一条",
      disabled: !canNext,
      onClick: () => canNext && onNext && onNext(),
    }),
  ]);

  const head = el("div", { className: "drawer-head" }, [
    el("strong", { text: latest.title || latest.handle || "SKU" }),
    el("button", { type: "button", className: "icon-btn", id: "drawer-close", text: "×", onClick: onClose }),
  ]);
  const meta = el("div", { className: "muted" }, [
    textLine(`${latest.brand || ""} · ${latest.sku || ""} · ${latest.currency || ""}`),
    textLine(
      `到手 ${formatMoney(
        display === "base" ? latest.price_base : latest.price,
        display === "base" ? fx.base : latest.currency
      )}`
    ),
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
    events.appendChild(
      el("div", {
        className: "muted",
        text: `${formatDateTime(e.captured_at)} ${e.event_type} ${e.detail || ""}`,
      })
    );
  }
  root.append(nav, head, meta, win, chartHost, cross, events);
  renderPriceChart(chartHost, {
    daily: detail.daily || [],
    display,
    currency: latest.currency || "USD",
    base: fx.base || "USD",
    latest,
  });
}

function textLine(t) {
  return el("div", { text: t });
}

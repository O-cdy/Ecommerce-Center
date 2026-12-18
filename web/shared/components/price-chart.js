import { clear, el } from "../dom.js";
import { formatMoney } from "../format.js";
import { anomalyBadgeText, isAnomalyPrice } from "../anomaly.js";

/**
 * Three chart modes:
 * - daily: normal polyline / single solid point
 * - oos-ref: latest valid price as soft reference point (out of stock)
 * - anomaly: text only, never draw fake points
 */
export function renderPriceChart(
  root,
  {
    daily = [],
    display = "native",
    currency = "USD",
    base = "USD",
    latest = null,
    mode = "auto",
  } = {}
) {
  clear(root);
  const cur = display === "base" ? base : currency;
  const latestPrice = latest
    ? display === "base"
      ? latest.price_base ?? latest.price_base_raw ?? latest.price
      : latest.price
    : null;
  const isAnomaly = mode === "anomaly" || isAnomalyPrice(latest, display);

  const points = daily
    .map((d) => ({
      date: d.business_date,
      price: display === "base" ? d.price_base : d.price_native ?? d.min_effective_price,
      compare: display === "base" ? d.compare_at_base : d.compare_at_native ?? d.compare_at_price,
    }))
    .filter((p) => p.price != null && Number(p.price) > 0);

  // Anomaly latest: never draw a fake line even if stale daily points exist with huge values
  if (isAnomaly) {
    const badge = anomalyBadgeText((latest && latest.anomaly_flags) || []) || "价格异常";
    root.appendChild(
      el("div", {
        className: "chart-anomaly muted",
        text: `${badge}：无有效价格趋势`,
        id: "chart-anomaly-msg",
      })
    );
    return;
  }

  if (!points.length) {
    const oos =
      mode === "oos-ref" ||
      (latest && latest.available === false && latestPrice != null && Number(latestPrice) > 0 && !isAnomaly);
    if (oos) {
      drawSingle(root, {
        price: Number(latestPrice),
        cur,
        soft: true,
        caption: "当前缺货 · 参考公开价",
      });
      return;
    }
    root.appendChild(el("div", { className: "muted", text: "无趋势数据" }));
    return;
  }

  const w = 360;
  const h = 140;
  const vals = points.flatMap((p) => [p.price, p.compare].filter((v) => v != null));
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const labelMax = Math.max(formatMoney(min, cur).length, formatMoney(max, cur).length);
  const padL = Math.min(120, Math.max(48, 8 + labelMax * 7));
  const padR = 16;
  const padY = 24;
  const xs = points.map((_, i) => padL + (i * (w - padL - padR)) / Math.max(points.length - 1, 1));
  const span = Math.max(max - min, 1);
  const y = (v) => h - padY - ((v - min) / span) * (h - padY * 2);
  const svgNS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  svg.setAttribute("class", "price-chart");
  svg.setAttribute("role", "img");
  svg.dataset.mode = "daily";

  // Y-axis end ticks in left gutter only; skip duplicate when flat range.
  const axisPairs =
    Math.abs(y(max) - y(min)) < 16
      ? [[max, padY]]
      : [
          [max, padY],
          [min, h - padY],
        ];
  for (const [val, anchor] of axisPairs) {
    const t = document.createElementNS(svgNS, "text");
    t.setAttribute("x", String(padL - 6));
    t.setAttribute("y", String(anchor + (anchor === padY ? 10 : -2)));
    t.setAttribute("text-anchor", "end");
    t.setAttribute("class", "axis-label");
    t.setAttribute("font-size", "10");
    t.textContent = formatMoney(val, cur);
    svg.appendChild(t);
  }

  function polyline(valsArr, cls) {
    const pts = valsArr
      .map((v, i) => (v == null ? null : `${xs[i]},${y(v)}`))
      .filter(Boolean)
      .join(" ");
    if (!pts) return;
    const pl = document.createElementNS(svgNS, "polyline");
    pl.setAttribute("points", pts);
    pl.setAttribute("class", cls);
    pl.setAttribute("fill", "none");
    svg.appendChild(pl);
  }

  if (points.length === 1) {
    const c = document.createElementNS(svgNS, "circle");
    c.setAttribute("cx", xs[0]);
    c.setAttribute("cy", y(points[0].price));
    c.setAttribute("r", "4");
    c.setAttribute("class", "pt");
    svg.appendChild(c);
    // Single-point value sits above the plot, not in the Y gutter.
    const t = document.createElementNS(svgNS, "text");
    t.setAttribute("x", String(Math.min(xs[0] + 8, w - padR)));
    t.setAttribute("y", String(Math.max(14, y(points[0].price) - 10)));
    t.setAttribute("text-anchor", xs[0] < padL + 40 ? "start" : "middle");
    t.setAttribute("class", "pt-label");
    t.textContent = formatMoney(points[0].price, cur);
    svg.appendChild(t);
  } else {
    polyline(
      points.map((p) => p.compare),
      "line-compare"
    );
    polyline(
      points.map((p) => p.price),
      "line-price"
    );
  }

  const legend = el("div", { className: "chart-legend" }, [
    el("span", { className: "lg-price", text: "到手价" }),
    el("span", { className: "lg-compare", text: "划线价" }),
  ]);
  const tip = el("div", {
    className: "chart-tip muted",
    text: `${points[0].date} → ${points[points.length - 1].date}`,
  });
  root.append(legend, svg, tip);

  svg.addEventListener("mousemove", (ev) => {
    const rect = svg.getBoundingClientRect();
    const x = ((ev.clientX - rect.left) / rect.width) * w;
    let best = 0;
    let bestDist = Infinity;
    xs.forEach((xi, i) => {
      const d = Math.abs(xi - x);
      if (d < bestDist) {
        bestDist = d;
        best = i;
      }
    });
    const p = points[best];
    tip.textContent = `${p.date} · ${formatMoney(p.price, cur)}`;
  });
}

function drawSingle(root, { price, cur, soft, caption }) {
  const w = 360;
  const h = 140;
  const svgNS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  svg.setAttribute("class", "price-chart" + (soft ? " soft-ref" : ""));
  svg.setAttribute("role", "img");
  svg.dataset.mode = soft ? "oos-ref" : "daily";
  const cx = w / 2;
  const cy = h / 2;
  if (soft) {
    const dash = document.createElementNS(svgNS, "line");
    dash.setAttribute("x1", String(cx - 40));
    dash.setAttribute("x2", String(cx + 40));
    dash.setAttribute("y1", String(cy));
    dash.setAttribute("y2", String(cy));
    dash.setAttribute("class", "line-ref");
    svg.appendChild(dash);
  }
  const c = document.createElementNS(svgNS, "circle");
  c.setAttribute("cx", String(cx));
  c.setAttribute("cy", String(cy));
  c.setAttribute("r", soft ? "5" : "4");
  c.setAttribute("class", soft ? "pt-ref" : "pt");
  svg.appendChild(c);
  const t = document.createElementNS(svgNS, "text");
  t.setAttribute("x", String(cx));
  t.setAttribute("y", String(cy - 12));
  t.setAttribute("text-anchor", "middle");
  t.setAttribute("class", "pt-label");
  t.textContent = formatMoney(price, cur);
  svg.appendChild(t);
  root.append(
    svg,
    el("div", { className: "chart-tip muted", id: "chart-oos-caption", text: caption || "" })
  );
}

import { clear, el } from "../dom.js";
import { formatMoney } from "../format.js";

export function renderPriceChart(root, { daily = [], display = "native", currency = "USD", base = "USD" } = {}) {
  clear(root);
  const points = daily
    .map((d) => ({
      date: d.business_date,
      price: display === "base" ? d.price_base : d.price_native ?? d.min_effective_price,
      compare: display === "base" ? d.compare_at_base : d.compare_at_native ?? d.compare_at_price,
    }))
    .filter((p) => p.price != null);
  const cur = display === "base" ? base : currency;
  if (!points.length) {
    root.appendChild(el("div", { className: "muted", text: "无趋势数据" }));
    return;
  }
  const w = 360;
  const h = 140;
  const pad = 24;
  const xs = points.map((_, i) => pad + (i * (w - pad * 2)) / Math.max(points.length - 1, 1));
  const vals = points.flatMap((p) => [p.price, p.compare].filter((v) => v != null));
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const span = Math.max(max - min, 1);
  const y = (v) => h - pad - ((v - min) / span) * (h - pad * 2);
  const svgNS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  svg.setAttribute("class", "price-chart");
  svg.setAttribute("role", "img");

  function polyline(valsArr, cls) {
    const pts = valsArr
      .map((v, i) => (v == null ? null : `${xs[i]},${y(v)}`))
      .filter(Boolean)
      .join(" ");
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
    const t = document.createElementNS(svgNS, "text");
    t.setAttribute("x", xs[0]);
    t.setAttribute("y", y(points[0].price) - 8);
    t.setAttribute("text-anchor", "middle");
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

  const tip = el("div", { className: "chart-tip muted", text: `${points[0].date} → ${points[points.length - 1].date}` });
  root.append(svg, tip);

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

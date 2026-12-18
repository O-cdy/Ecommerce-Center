import { clear, el } from "../dom.js";
import {
  formatDateTime,
  formatDeltaPct,
  formatDiscount,
  formatEventDetail,
  formatMoney,
} from "../format.js";
import { renderPriceChart } from "./price-chart.js";
import { renderVariantLadder } from "./variant-ladder.js";

function shortDomain(baseUrl) {
  let s = (baseUrl || "").trim();
  if (!s) return "";
  if (s.includes("://")) s = s.split("://", 2)[1];
  s = s.split("/", 1)[0].split("@").pop() || "";
  if (s.startsWith("www.")) s = s.slice(4);
  return s;
}

function safeHttpUrl(u) {
  const s = String(u || "").trim();
  if (!/^https?:\/\//i.test(s)) return "";
  return s;
}

function optionText(raw) {
  if (raw == null || raw === "") return "";
  if (typeof raw === "object") {
    try {
      return Object.values(raw).filter(Boolean).join(" / ");
    } catch {
      return "";
    }
  }
  const s = String(raw).trim();
  if (s.startsWith("{") || s.startsWith("[")) {
    try {
      const j = JSON.parse(s);
      if (Array.isArray(j)) return j.filter(Boolean).join(" / ");
      if (j && typeof j === "object") return Object.values(j).filter(Boolean).join(" / ");
    } catch {
      /* keep */
    }
  }
  return s;
}

function groupCrossSite(rows, selfOpts) {
  const bySite = new Map();
  for (const c of rows || []) {
    const sid = c.site_id || "";
    if (!bySite.has(sid)) bySite.set(sid, []);
    bySite.get(sid).push(c);
  }
  const groups = [];
  for (const [, list] of bySite) {
    list.sort((a, b) => {
      const ao = optionText(a.option_values) === selfOpts ? 0 : 1;
      const bo = optionText(b.option_values) === selfOpts ? 0 : 1;
      return ao - bo;
    });
    groups.push({ primary: list[0], rest: list.slice(1) });
  }
  return groups;
}

export function renderSkuDrawer(
  root,
  {
    open,
    detail,
    display = "native",
    position = null,
    sourceHint = "",
    projectId = "",
    onClose,
    onWindow,
    onPrev,
    onNext,
    onOpenVariant,
  } = {}
) {
  clear(root);
  root.className = "sku-drawer" + (open ? " open" : "");
  root.hidden = !open;

  let backdrop = document.getElementById("sku-drawer-backdrop");
  if (!backdrop) {
    backdrop = el("button", {
      type: "button",
      id: "sku-drawer-backdrop",
      className: "sku-drawer-backdrop",
      "aria-label": "关闭详情",
    });
    document.body.appendChild(backdrop);
  }
  backdrop.hidden = !open;
  backdrop.onclick = () => onClose && onClose();

  if (!open || !detail) return;
  const latest = detail.latest || {};
  const fx = detail.fx_meta || {};
  const idx = position && position.index != null ? position.index : null;
  const total = position && position.total != null ? position.total : null;
  const offPage = idx == null || idx < 0;
  const canPrev = !offPage && position ? Boolean(position.hasPrev) : false;
  const canNext = !offPage && position ? Boolean(position.hasNext) : false;
  const selfOpts = latest.variant_label || optionText(latest.option_values);

  const navChildren = [];
  if (offPage) {
    navChildren.push(
      el("span", {
        id: "drawer-pos",
        className: "muted",
        text: sourceHint || "来自 Insight 异动 / 直达详情",
      })
    );
  } else {
    navChildren.push(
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
        text: total != null ? `第 ${idx + 1} / 共 ${total} 条` : "—",
      }),
      el("button", {
        type: "button",
        id: "drawer-next",
        className: "btn wide",
        text: "下一条",
        disabled: !canNext,
        onClick: () => canNext && onNext && onNext(),
      })
    );
  }
  const nav = el("div", { className: "drawer-nav" }, navChildren);

  const closeBtn = el("button", {
    type: "button",
    className: "icon-btn drawer-close",
    id: "drawer-close",
    text: "×",
    "aria-label": "关闭",
    onClick: onClose,
  });
  const headChildren = [
    el("div", { className: "drawer-title-block" }, [
      el("strong", { text: latest.product_title || latest.title || latest.handle || "SKU" }),
      latest.variant_label
        ? el("div", {
            className: "variant-current-chip",
            text: `当前规格：${latest.variant_label}`,
          })
        : null,
    ]),
    closeBtn,
  ];
  const head = el("div", { className: "drawer-head" }, headChildren);

  const imgUrl = latest.featured_image || "";
  let thumb;
  if (imgUrl) {
    thumb = el("img", {
      className: "drawer-thumb",
      src: imgUrl,
      alt: "",
      width: "96",
      height: "96",
      loading: "lazy",
      referrerPolicy: "no-referrer",
    });
    thumb.onerror = () => {
      thumb.replaceWith(el("div", { className: "drawer-thumb-ph", text: "无图" }));
    };
  } else {
    thumb = el("div", { className: "drawer-thumb-ph", text: "无图" });
  }

  const siteLine = [latest.brand, latest.region, shortDomain(latest.base_url)].filter(Boolean).join(" · ");
  const priceNative = formatMoney(latest.price, latest.currency);
  const priceShow =
    display === "base"
      ? formatMoney(latest.price_base, fx.base || "USD")
      : priceNative;
  const metaBits = [
    siteLine,
    latest.sku ? `SKU ${latest.sku}` : "",
    latest.available ? "可售" : "缺货",
    latest.compare_at_price != null ? `划线 ${formatMoney(latest.compare_at_price, latest.currency)}` : "",
    latest.is_valid_promo ? `折扣 ${formatDiscount(latest.discount_rate)}` : "",
    `日变幅 ${formatDeltaPct(latest.price, latest.prev_price)}`,
  ].filter(Boolean);

  const meta = el("div", { className: "drawer-hero-body muted" }, [
    el("div", { text: metaBits.join(" · ") }),
    el("div", { text: `到手 ${priceShow}` }),
    display === "base"
      ? el("div", {
          text: `原币 ${latest.currency || "—"} ${priceNative} · 已折算 ${fx.base || "USD"}`,
        })
      : null,
  ]);
  if ((latest.anomaly_flags || []).length) {
    meta.appendChild(el("span", { className: "pill warn", text: latest.anomaly_flags.join(",") }));
  }
  const productUrl = safeHttpUrl(latest.source_url);
  if (productUrl) {
    meta.appendChild(
      el("a", {
        className: "btn wide",
        href: productUrl,
        target: "_blank",
        rel: "noopener noreferrer",
        text: "打开官网商品页",
        style: "display:inline-flex;margin-top:8px",
      })
    );
  }
  const hero = el("div", { className: "drawer-hero" }, [thumb, meta]);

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
  const ladderHost = el("div", { className: "variant-ladder-host", id: "variant-ladder" });
  const cross = el("div", { className: "cross-site" });
  cross.appendChild(el("strong", { text: "跨站" }));
  const groups = groupCrossSite(detail.cross_site || [], selfOpts);
  if (!groups.length) cross.appendChild(el("div", { className: "muted", text: "无匹配" }));
  else {
    for (const g of groups) {
      const c = g.primary;
      const label = [c.brand, c.region || shortDomain(c.base_url), optionText(c.option_values)]
        .filter(Boolean)
        .join(" · ");
      const block = el("div", { className: "cross-site-group" }, [
        el("button", {
          type: "button",
          className: "linkish",
          text: `${label} · ${formatMoney(c.price, c.currency)}`,
          onClick: () => c.variant_id && onOpenVariant && onOpenVariant(c.variant_id),
        }),
      ]);
      if (g.rest.length) {
        block.appendChild(
          el("button", {
            type: "button",
            className: "linkish cross-site-more muted",
            text: `同站另有 ${g.rest.length} 个变体`,
            onClick: (ev) => {
              ev.stopPropagation();
              const box = el("div", { className: "cross-site-rest" });
              for (const r of g.rest) {
                box.appendChild(
                  el("button", {
                    type: "button",
                    className: "linkish",
                    style: "display:block",
                    text: `${optionText(r.option_values) || r.sku || r.variant_id} · ${formatMoney(r.price, r.currency)}`,
                    onClick: () => r.variant_id && onOpenVariant && onOpenVariant(r.variant_id),
                  })
                );
              }
              block.appendChild(box);
            },
          })
        );
      }
      cross.appendChild(block);
    }
  }
  const events = el("div", { className: "drawer-events" });
  events.appendChild(el("strong", { text: "事件" }));
  for (const e of (detail.events || []).slice(0, 12)) {
    const detailTxt = formatEventDetail(e.detail, e.currency || latest.currency);
    events.appendChild(
      el("div", {
        className: "muted",
        text: `${formatDateTime(e.captured_at)} ${e.event_type} ${detailTxt}`,
      })
    );
  }
  root.append(nav, head, hero, win, chartHost, ladderHost, cross, events);
  renderPriceChart(chartHost, {
    daily: detail.daily || [],
    display,
    currency: latest.currency || "USD",
    base: fx.base || "USD",
    latest,
  });
  if (latest.product_id && projectId) {
    renderVariantLadder(ladderHost, {
      projectId,
      productId: latest.product_id,
      currentVariantId: latest.variant_id,
      currentLatest: latest,
      display,
      fxBase: fx.base || "USD",
      pageSize: 15,
      onOpenVariant,
    });
  } else {
    ladderHost.hidden = true;
  }
  queueMicrotask(() => closeBtn.focus());
}

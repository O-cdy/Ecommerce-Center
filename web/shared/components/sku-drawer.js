import { clear, el } from "../dom.js";
import {
  formatDateTime,
  formatDeltaPct,
  formatDiscount,
  formatEventDetail,
  formatMoney,
} from "../format.js";
import { anomalyBadgeText } from "../anomaly.js";
import { renderPriceChart } from "./price-chart.js";
import { renderVariantLadder } from "./variant-ladder.js";
import { availLabel, eventLabel, t } from "../board-i18n.js";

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

function showToast(msg) {
  let t = document.getElementById("oh-toast") || document.getElementById("si-toast");
  if (!t) {
    t = el("div", { id: "oh-toast", className: "oh-toast si-toast", hidden: true });
    document.body.appendChild(t);
  }
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => {
    t.hidden = true;
  }, 1400);
}

function crossPriceNodes(c, fxBase, extra = []) {
  const main =
    c.price_base != null
      ? formatMoney(c.price_base, fxBase)
      : c.price != null
        ? formatMoney(c.price, c.currency)
        : "—";
  const cur = String(c.currency || "").toUpperCase();
  const base = String(fxBase || "USD").toUpperCase();
  // Native already USD (or same as base): do not stack a duplicate muted line
  const showNative = c.price != null && cur && cur !== base;
  return el("div", { className: "cross-price" }, [
    el("div", { className: "price-main", text: main }),
    showNative ? el("div", { className: "muted", text: formatMoney(c.price, c.currency) }) : null,
    ...extra,
  ]);
}

function renderCrossSite(host, rows, latest, fxBase, onOpenVariant) {
  clear(host);
  host.appendChild(el("strong", { text: "跨站比价" }));
  const list = rows || [];
  if (!list.length) {
    host.appendChild(el("div", { className: "muted", text: "无匹配" }));
    return;
  }
  const l1 = list.filter((r) => r.match_tier === "l1");
  const l2 = list.filter((r) => r.match_tier !== "l1");

  if (l1.length) {
    host.appendChild(el("div", { className: "cross-tier-label", text: "L1 跨站同款比价" }));
    for (const c of l1) {
      const delta = c.delta_pct_vs_self;
      const badge =
        delta == null
          ? null
          : el("span", {
              className: "pill " + (delta < 0 ? "ok" : delta > 0 ? "bad" : ""),
              text: `${delta > 0 ? "+" : ""}${delta}%`,
            });
      const label = [c.brand, c.region || shortDomain(c.base_url), optionText(c.option_values) || c.sku]
        .filter(Boolean)
        .join(" · ");
      host.appendChild(
        el("button", {
          type: "button",
          className: "cross-site-row",
          onClick: () => c.variant_id && onOpenVariant && onOpenVariant(c.variant_id),
        }, [
          el("div", { className: "cross-main" }, [
            el("div", { text: label }),
            el("div", { className: "muted", text: c.sku || "" }),
          ]),
          crossPriceNodes(c, fxBase, badge ? [badge] : []),
        ])
      );
    }
  } else {
    host.appendChild(el("div", { className: "muted", text: "暂无跨站同款（L1）" }));
  }

  if (l2.length) {
    const wrap = el("div", { className: "cross-l2" });
    const toggle = el("button", {
      type: "button",
      className: "linkish",
      text: `同商品页其他站点（规格不同，仅供参考）· ${l2.length}`,
      onClick: () => {
        box.hidden = !box.hidden;
      },
    });
    const box = el("div", { className: "cross-l2-list", hidden: true });
    for (const c of l2) {
      const label = [c.brand, c.region || shortDomain(c.base_url), optionText(c.option_values) || c.sku]
        .filter(Boolean)
        .join(" · ");
      box.appendChild(
        el("button", {
          type: "button",
          className: "cross-site-row",
          onClick: () => c.variant_id && onOpenVariant && onOpenVariant(c.variant_id),
        }, [
          el("div", { className: "cross-main" }, [
            el("div", { text: label }),
            el("div", { className: "muted", text: "规格不同 · 不计算价差" }),
          ]),
          crossPriceNodes(c, fxBase),
        ])
      );
    }
    wrap.append(toggle, box);
    host.appendChild(wrap);
  }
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
    canGoBack = false,
    onBack,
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
  const fxBase = fx.base || "USD";
  const idx = position && position.index != null ? position.index : null;
  const total = position && position.total != null ? position.total : null;
  const offPage = idx == null || idx < 0;
  const canPrev = !offPage && position ? Boolean(position.hasPrev) : false;
  const canNext = !offPage && position ? Boolean(position.hasNext) : false;

  const closeBtn = el("button", {
    type: "button",
    className: "icon-btn drawer-close",
    id: "drawer-close",
    text: "×",
    "aria-label": "关闭",
    onClick: onClose,
  });

  const priceNative = formatMoney(latest.price, latest.currency);
  const priceShow =
    display === "base" ? formatMoney(latest.price_base, fxBase) : priceNative;
  const compareOk =
    latest.compare_at_price != null &&
    latest.price != null &&
    Number(latest.compare_at_price) > Number(latest.price);

  const stickyMeta = [
    availLabel(latest.available),
    latest.is_valid_promo ? t(`折扣 ${formatDiscount(latest.discount_rate)}`, `Discount ${formatDiscount(latest.discount_rate)}`) : "",
    compareOk ? t(`划线 ${formatMoney(latest.compare_at_price, latest.currency)}`, `Compare ${formatMoney(latest.compare_at_price, latest.currency)}`) : "",
  ].filter(Boolean);

  const productUrl = safeHttpUrl(latest.source_url);
  const sticky = el("div", { className: "drawer-sticky-head" }, [
    canGoBack
      ? el("button", {
          type: "button",
          className: "linkish drawer-back",
          text: "← 返回上一条",
          onClick: () => onBack && onBack(),
        })
      : null,
    el("div", { className: "drawer-sticky-top" }, [
      el("div", { className: "drawer-title-block" }, [
        el("strong", { text: latest.product_title || latest.title || latest.handle || "SKU" }),
        latest.variant_label
          ? el("div", { className: "variant-current-chip", text: `当前规格：${latest.variant_label}` })
          : null,
      ]),
      closeBtn,
    ]),
    el("div", { className: "drawer-sticky-price" }, [
      el("div", { className: "price-main", text: `到手 ${priceShow}` }),
      el("div", { className: "muted", text: stickyMeta.join(" · ") }),
    ]),
    el("div", { className: "drawer-sticky-actions" }, [
      latest.sku
        ? el("button", {
            type: "button",
            className: "btn wide",
            text: `复制 SKU`,
            onClick: () => {
              navigator.clipboard?.writeText(latest.sku).catch(() => {});
              showToast("已复制 SKU");
            },
          })
        : null,
      productUrl
        ? el("a", {
            className: "btn wide",
            href: productUrl,
            target: "_blank",
            rel: "noopener noreferrer",
            text: "官网直达",
          })
        : null,
    ]),
  ]);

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

  const siteLine = [latest.brand, latest.region, shortDomain(latest.base_url)].filter(Boolean).join(" · ");
  const badge = anomalyBadgeText(latest.anomaly_flags || []);
  const bodyBits = [
    siteLine,
    latest.sku ? `SKU ${latest.sku}` : "",
    `日变幅 ${formatDeltaPct(latest.price, latest.prev_price)}`,
  ].filter(Boolean);
  const heroBody = el("div", { className: "drawer-hero-body muted" }, [
    el("div", { text: bodyBits.join(" · ") }),
    display === "base"
      ? el("div", { text: `原币 ${latest.currency || "—"} ${priceNative}` })
      : null,
    badge ? el("span", { className: "pill warn", text: badge }) : null,
  ]);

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
  const hero = el("div", { className: "drawer-hero" }, [thumb, heroBody]);

  const win = el("div", { className: "chrome-seg" }, [
    ...["7", "30", "90", "all"].map((w) =>
      el("button", {
        type: "button",
        className: "btn wide",
        text: w === "all" ? t("全部", "All") : t(w + "天", w + "d"),
        "aria-pressed": String(detail.window || "30") === w,
        onClick: () => onWindow && onWindow(w),
      })
    ),
  ]);
  const chartHost = el("div", { className: "chart-host" });
  const ladderHost = el("div", { className: "variant-ladder-host", id: "variant-ladder" });
  const cross = el("div", { className: "cross-site" });
  renderCrossSite(cross, detail.cross_site || [], latest, fxBase, onOpenVariant);

  const events = el("div", { className: "drawer-events" });
  const evs = detail.events || [];
  if (!evs.length) {
    events.appendChild(el("div", { className: "muted", text: t("暂无事件记录", "No events yet") }));
  } else {
    const first = evs.find((e) => e.event_type === "first_seen") || evs[evs.length - 1];
    events.appendChild(
      el("div", {
        className: "muted",
        text: `${t("最近动态", "Latest")}: ${formatDateTime(first.captured_at)} ${eventLabel(first.event_type)}${t("（完整事件时间轴下阶段迭代）", " (full event timeline comes later)")}`,
      })
    );
  }

  const body = el("div", { className: "drawer-body" }, [
    nav,
    hero,
    win,
    chartHost,
    ladderHost,
    cross,
    events,
  ]);
  root.append(sticky, body);

  renderPriceChart(chartHost, {
    daily: detail.daily || [],
    display,
    currency: latest.currency || "USD",
    base: fxBase,
    latest,
  });
  if (latest.product_id && projectId) {
    renderVariantLadder(ladderHost, {
      projectId,
      productId: latest.product_id,
      currentVariantId: latest.variant_id,
      currentLatest: latest,
      display,
      fxBase,
      pageSize: 15,
      onOpenVariant,
    });
  } else {
    ladderHost.hidden = true;
  }
  queueMicrotask(() => closeBtn.focus());
}

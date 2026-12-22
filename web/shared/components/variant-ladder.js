import { clear, el } from "../dom.js";
import { formatDiscount, formatMoney } from "../format.js";
import { apiFetch } from "../api.js";
import { availLabel, t } from "../board-i18n.js";

/**
 * Same-product price ladder. Drawer path: no board filters (full ladder).
 * Pins detail.latest at top when current variant is outside the first page.
 */
export async function renderVariantLadder(
  root,
  {
    projectId,
    productId,
    currentVariantId,
    currentLatest = null,
    display = "native",
    fxBase = "USD",
    pageSize = 15,
    onOpenVariant,
  } = {}
) {
  clear(root);
  if (!projectId || !productId) {
    root.hidden = true;
    return;
  }
  root.hidden = false;
  root.className = "variant-ladder";
  root.appendChild(el("div", { className: "muted", text: "加载同品规格…" }));

  let offset = 0;
  let total = 0;
  let loaded = [];
  let filterQ = "";
  let productTitle = "";

  async function loadMore() {
    const q = new URLSearchParams({
      limit: String(pageSize),
      offset: String(offset),
      display,
    });
    const data = await apiFetch(
      "product-variants",
      `/api/projects/${projectId}/products/${productId}/variants?${q}`
    );
    total = Number(data.total || 0);
    const batch = data.variants || [];
    loaded = loaded.concat(batch);
    offset += batch.length;
    productTitle = data.product_title || productTitle;
    paint();
  }

  function filtered() {
    const q = filterQ.trim().toLowerCase();
    if (!q) return loaded;
    return loaded.filter((v) => {
      const hay = `${v.variant_label || ""} ${v.sku || ""} ${v.variant_id || ""}`.toLowerCase();
      return hay.includes(q);
    });
  }

  function paint() {
    clear(root);
    const head = el("div", { className: "ladder-head" }, [
      el("strong", { text: `同品其他规格（${total}）` }),
      productTitle ? el("span", { className: "muted", text: productTitle }) : null,
    ]);
    if (total > 8) {
      head.appendChild(
        el("input", {
          type: "search",
          className: "ladder-filter",
          placeholder: "筛选规格 / SKU",
          value: filterQ,
          "aria-label": "筛选同品规格",
          onInput: (e) => {
            filterQ = e.target.value || "";
            paint();
          },
        })
      );
    }
    const ids = new Set(loaded.map((v) => v.variant_id));
    const needPin = Boolean(currentVariantId && currentLatest && !ids.has(currentVariantId));
    const rows = filtered();
    const scrollable = total > 6;
    const list = el("div", {
      className: "ladder-list" + (scrollable ? " is-scroll" : ""),
      role: "list",
    });

    if (needPin && !filterQ.trim()) {
      list.appendChild(
        rowFromLatest(currentLatest, display, fxBase, true, () =>
          onOpenVariant && onOpenVariant(currentVariantId)
        )
      );
    }
    for (const v of rows) {
      const isCurrent = v.variant_id === currentVariantId;
      list.appendChild(
        rowFromVariant(v, display, fxBase, isCurrent, () => onOpenVariant && onOpenVariant(v.variant_id))
      );
    }
    if (!rows.length) {
      list.appendChild(el("div", { className: "muted", text: "无匹配规格" }));
    }

    root.append(head, list);
    if (loaded.length < total) {
      root.appendChild(
        el("button", {
          type: "button",
          className: "btn wide",
          text: `加载更多（已 ${loaded.length}/${total}）`,
          onClick: () => loadMore().catch((e) => console.error(e)),
        })
      );
    }
  }

  try {
    await loadMore();
  } catch (e) {
    clear(root);
    root.appendChild(el("div", { className: "muted", text: e.message || "同品规格加载失败" }));
  }
}

function rowFromVariant(v, display, fxBase, isCurrent, onClick) {
  const price = display === "base" ? v.price_base : v.price;
  const cur = display === "base" ? fxBase : v.currency;
  return el(
    "button",
    {
      type: "button",
      className: "ladder-row" + (isCurrent ? " is-current" : ""),
      role: "listitem",
      onClick,
    },
    [
      el("div", { className: "ladder-row-top" }, [
        el("div", {
          className: "ladder-label",
          text: v.variant_label || v.sku || v.variant_id,
          title: v.variant_label || "",
        }),
        el("div", { className: "ladder-price price-main", text: formatMoney(price, cur) }),
      ]),
      el("div", { className: "ladder-row-bottom" }, [
        el("div", { className: "muted ladder-sku", text: v.sku || "" }),
        el("div", {
          className: "muted",
          text: [
            availLabel(v.available),
            v.is_valid_promo ? t(`折扣 ${formatDiscount(v.discount_rate)}`, `Discount ${formatDiscount(v.discount_rate)}`) : "",
          ]
            .filter(Boolean)
            .join(" · "),
        }),
      ]),
    ]
  );
}

function rowFromLatest(latest, display, fxBase, isCurrent, onClick) {
  return rowFromVariant(
    {
      variant_id: latest.variant_id,
      variant_label: latest.variant_label
        ? `当前规格 · ${latest.variant_label}`
        : "当前规格",
      sku: latest.sku,
      price: latest.price,
      price_base: latest.price_base,
      currency: latest.currency,
      discount_rate: latest.discount_rate,
      is_valid_promo: latest.is_valid_promo,
      available: latest.available,
    },
    display,
    fxBase,
    isCurrent,
    onClick
  );
}

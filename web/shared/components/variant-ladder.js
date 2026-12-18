import { clear, el } from "../dom.js";
import { formatDiscount, formatMoney } from "../format.js";
import { apiFetch } from "../api.js";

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
    paint(data.product_title || "");
  }

  function paint(productTitle) {
    clear(root);
    const head = el("div", { className: "ladder-head" }, [
      el("strong", { text: `同品其他规格（${total}）` }),
      productTitle ? el("span", { className: "muted", text: productTitle }) : null,
    ]);
    const list = el("div", { className: "ladder-list", role: "list" });

    const ids = new Set(loaded.map((v) => v.variant_id));
    // Pin "当前规格" while current variant is outside loaded pages (incl. >15).
    const needPin = Boolean(currentVariantId && currentLatest && !ids.has(currentVariantId));

    if (needPin) {
      list.appendChild(
        rowFromLatest(currentLatest, display, fxBase, true, () => onOpenVariant && onOpenVariant(currentVariantId))
      );
    }

    for (const v of loaded) {
      const isCurrent = v.variant_id === currentVariantId;
      list.appendChild(
        rowFromVariant(v, display, fxBase, isCurrent, () => onOpenVariant && onOpenVariant(v.variant_id))
      );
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
  const compare =
    display === "base"
      ? v.compare_at_price != null && v.price && v.price_base != null
        ? (v.compare_at_price / v.price) * v.price_base
        : null
      : v.compare_at_price;
  return el(
    "button",
    {
      type: "button",
      className: "ladder-row" + (isCurrent ? " is-current" : ""),
      role: "listitem",
      onClick,
    },
    [
      el("div", { className: "ladder-main" }, [
        el("div", {
          className: "ladder-label",
          text: v.variant_label || v.sku || v.variant_id,
          title: v.variant_label || "",
        }),
        el("div", { className: "muted", text: v.sku || "" }),
      ]),
      el("div", { className: "ladder-price" }, [
        el("div", { className: "price-main", text: formatMoney(price, cur) }),
        compare != null
          ? el("div", { className: "price-compare muted", text: formatMoney(compare, cur) })
          : null,
        v.is_valid_promo
          ? el("div", { className: "muted", text: `折扣 ${formatDiscount(v.discount_rate)}` })
          : null,
        el("div", {
          className: "muted",
          text: v.available ? "可售" : "缺货",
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
      compare_at_price: latest.compare_at_price,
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

# ADR 0003：变体双行标签与按产品聚合视图

- 状态：已采纳
- 日期：2026-12-18
- 产品仓：`products/shop-intel`（本轮不改底座仓库）

## 背景

SKU 扁平行把规格信息挤在标题里，多规格商品难扫；抽屉内「同品梯队」与表行文案曾各写一套 option 拼接。同时需要「按产品聚合」浏览，但不能拆 KPI 口径或另起缓存层。

## 决策

1. **权威标签**：`analytics/variant_label.py` 的 `build_variant_label(option_values, product_title)` 为唯一文案源；`/skus`、`/skus/{id}`、`/products/{id}/variants` 统一下发 `variant_label` + `product_id`。前端列表/抽屉主路径不再自拼 option。
2. **按产品聚合**：`GET /skus?group_by=product` 返回 `products[]`（含 `variant_count`、`price_min/max`、`promo_count`、`sample_sku`、`sample_variant_label`）。`price_min/max` 排除 `price IS NULL OR price <= 0`；`sort=price_min` 按基币 `price_base` 排序，与扁平 `/skus` 一致。
3. **子行与梯队分流**：`GET /products/{id}/variants` 支持可选筛选 `q, promo, available, kpi`（及 days/brand/site/region）。表展开子行**透传**当前看板筛选，保证父行 `variant_count` 与子行数一致；详情抽屉「同品梯队」**不传**筛选，始终展示同品完整价格梯队。
4. **超 15 变体**：展开默认 15；抽屉梯队分页。若当前 `variant_id` 不在已加载页内，用 `detail.latest` 在梯队顶部置顶「当前规格」对照行。
5. **视图切换**：URL `view_mode=sku|product`。排序映射：`price↔price_min`、`discount↔discount_max`；`delta` / 不支持的字段回退 `updated_at`。KPI / Insight 强制回 SKU 视图。`<1024px` 卡片兼容 `products[]`。
6. **只读验收**：正式库 SHA 硬基线；实数截图走 runtime copy + `SHOP_INTEL_DISABLE_WORKER=1`。`/skus` 不走 overview 缓存，本轮不动 `cache.py`。

## 后果

- 好处：表双行与抽屉梯队同源；聚合与扁平筛选可对齐；正式库不再被验收 worker 写脏。
- 代价：产品仓内 `web/vendor/oh/topbar.js` 视图段固定「看板/管理」（中文优先）；与根仓 vendor 再 sync 时需保留该差异或回写根仓。
- 未做：底座文档/提交；overview 缓存层扩展。

# ADR 0004 — 表格引擎 / 抽屉 / 筛选分层 UX 根因重构

- 状态：Accepted
- 日期：2026-12-18
- 基线提交：`974cead`（本 ADR 落地后的产品仓提交见 DEVLOG）

## 背景

看板表格、抽屉与筛选在真实视口下出现列宽退化、SKU 表头吸顶失效、子行不可读、跨站混比、筛选「市场/国家」混装等问题。根因在 CSS（`th/td` 同挂 `position`/`clamp` 宽）与契约语义，而非单点补丁。

## 决策

1. **列宽引擎**：`<colgroup>` + CSS 变量像素断点；`position: relative` 仅限 `td.col-sku`；子行用 `td > .child-title-inner` 承载 flex。
2. **抽屉**：sticky 头 + 单滚动 body；梯队两行卡 + `total>8` 过滤；`drawerStack` 回退；跨站 L1/L2 + `price_base` 价差。
3. **异常价**：`web/shared/anomaly.js` 中文徽章 SSOT，禁止英文枚举直出。
4. **筛选**：可选 `market` 与 `regions` 求交集；主栏市场/国家拆分 +「更多筛选」弹层；默认排序在售优先且异常价沉底。
5. **工程约束**：只读正式库；开发/验收用 runtime copy + `SHOP_INTEL_DISABLE_WORKER=1`；正式库 SHA 门禁；产品仓 `web/vendor/oh/topbar.js` 可与根仓 vendor 有意差异，本轮不改根仓。

## 后果

- 旧客户端只传 `region(s)` 行为不变；`market` 向前兼容。
- accept 增加像素/滚动态与 390 断言。
- 本轮不做抽屉「事件」时间轴联动。

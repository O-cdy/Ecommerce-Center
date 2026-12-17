# 阶段 4 里程碑（本轮不执行）

## 切片 2（触发：阶段 3 Acceptance Gate 通过）

- [x] 高保真对齐 `docs/layout/phase1-wireframes.html` 与 `tokens.css`（运行态 `web/shared/tokens.css`）
- [x] Frankfurter 每日汇率 + 仓库内版本化兜底表（`fx/` + scheduler 日更）
- [x] 筛选 / KPI / 趋势完整化；看板列表分页（`analytics/` + Board ES 组件）
- [x] Admin 四 Tab（项目 / 站点 / 汇率 / 任务 seen）
- [x] `accept_browser` 扩面 + 测试三件套正式库指纹不变
- 计划落盘：`docs/plans/2026-12-17-slice2-board-fx-analytics.md`

## 底座回写（触发：真站闭环稳定 ≥1 个完整业务日）

按产品 ADR 0001 / 0002：

- 回写底座 `docs/specs/product-architecture.md` 与底座 ADR：service 默认基线、挂载约定
- 新增适合 shop-intel 的侧栏图标（另开底座 ADR，不改宪法）
- **本期仍不改** OHarness 底座仓

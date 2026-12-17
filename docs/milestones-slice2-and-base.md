# 阶段 4 里程碑（本轮不执行）

## 切片 2（触发：阶段 3 Acceptance Gate 通过）

- 高保真对齐 `docs/layout/phase1-wireframes.html` 与 `tokens.css`
- Frankfurter 每日汇率 + 仓库内版本化兜底表
- 筛选 / KPI / 趋势完整化；看板列表分页（避免一次渲染数千行）

## 底座回写（触发：真站闭环稳定 ≥1 个完整业务日）

按产品 ADR 0001 / 0002：

- 回写底座 `docs/specs/product-architecture.md` 与底座 ADR：service 默认基线、挂载约定
- 新增适合 shop-intel 的侧栏图标（另开底座 ADR，不改宪法）
- **本期仍不改** OHarness 底座仓

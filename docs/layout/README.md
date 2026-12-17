# 一期布局示意图（已冻结）

- 打开：`phase1-wireframes.html`（同目录 `tokens.css`；无构建、无 CDN）
- **状态：已冻结。** 不再反复磨图；实现时对照本目录抄到 `web/`，确认前不要提前抄。
- 用途：宿主视口、解耦边界、56px 单行顶栏、BoardCore、固定抽屉、根域名发现勾选流
- 预览控制条可折叠；「自检」调试文案仅在开启「边界叠层」时显示
- 独立/外发宿主：单列 `minmax(0, 1fr)`，避免侧栏隐藏后白屏
- 展示名：页内 `CONFIG.display_name` ↔ `manifest.json`

下一刀：按 `docs/plans/2026-12-17-vertical-slice-collect-store.md` 写采集与落库，不在本目录继续改交互。

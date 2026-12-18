# 测试清单 · 方案 B（同页顶栏 + region / 深色）

UTC 基线：2026-12-18T08:22:59Z

## 自动门禁（已跑）

- [x] `python -m pytest` → 68 passed
- [x] `python scripts/sync_oh_vendor.py --check` → VENDOR_OK
- [x] `python scripts/bench_board_query.py`（2d）→ BENCH_OK p95≈247ms
- [x] `python scripts/bench_board_query.py --days 30` → BENCH_OK p95≈244ms
- [x] `python scripts/http_skus_bench.py` → HTTP_BENCH_OK p95_max≈105ms
- [x] `python scripts/smoke_collect.py` → SMOKE_OK / prod DB unchanged
- [x] `python scripts/accept_browser.py` ×2 → ACCEPT_BROWSER_OK
- [x] 正式库 SHA256 实施前后一致：`df014c025470e1ea25dc335e14d7532a9026c6c704846bdd98bb17ea5c7d0aad`

## 手工抽查（可选）

- [ ] `/` 与 `/web/shell/`：单顶栏，看板|管理同页切换，无 `#board-frame` / `#shell-rail`
- [ ] 1280 与约 1228（减侧栏）筛选无假裁切，紧凑密度可见 ≥14 行
- [ ] 390：卡片视图 + 顶栏 overflow；无产品侧栏遮挡
- [ ] 市场 region 筛选后站点级联；清空含 region
- [ ] 异动 0/N 浮层；深色下 select / 抽屉 / Admin 表可读
- [ ] `/web/admin/` ← 返回 `/web/shell/?view=board`
- [ ] `?host=export` 隐藏项目/管理/settings

## 明确不做（本期）

- [ ] 底座 iframe 实机挂 `:8767`（ADR 0007 延期）

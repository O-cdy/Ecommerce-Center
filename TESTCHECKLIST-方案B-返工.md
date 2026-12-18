# 测试清单 · 方案 B 根因返工（双层画布 + 底座直连 8767）

UTC 基线：2026-12-18T09:10:00Z · 根仓 `0fd6c41`

## 自动门禁（已跑）

- [x] `python src/write_shell.py`（根仓）→ `var/shell.html`
- [x] `python tools/check_products.py` → 2 enabled；shop-intel → `index.html`
- [x] `python scripts/sync_oh_vendor.py --check` → VENDOR_OK
- [x] `python -m pytest` → 69 passed（含 IE∈欧洲、选 site 后 regions 仍全）
- [x] `python scripts/smoke_collect.py` → SMOKE_OK / prod unchanged（须先停 8767）
- [x] `python scripts/accept_browser.py` ×2 → ACCEPT_BROWSER_OK
- [x] accept 期间正式库未再变；**封印 SHA 已漂移**（见 DEVLOG 事故）：现 `52364be609899764706528843ce804b1dc250460d29d1f7fc0d0089aeb6b9905`

## 截图自审（gitignore `data/accept-artifacts/`）

- [x] `board-1280-light.png` / `board-1280-dark.png` — 双卡、异动同行、密度胶囊、分页两端
- [x] `board-2560-light.png` / `board-2560-dark.png` — 无表尾断层
- [x] `board-390-light.png` — 卡片视图；KPI 可横滑
- [x] `board-1280-drawer.png` — 抽屉顶 ≥48
- [x] `entry-online-redirect.png` / `entry-offline-degraded.png`
- [x] `shell-8767-online.png` / `shell-entry-8767-online.png` / `shell-file-*.png` / `shell-8780-*.png` / `shell-entry-offline.png`

## 手工抽查

- [x] `product.json` entry 仍为相对 `index.html`（未写 http）
- [x] 8767 当前用 runtime copy 启动，避免再写正式库
- [ ] 底座主题/语言切到 iframe 内实时同步（postMessage `"*"` + source 校验）— 建议本机再点验一次

## 明确事故

- 正式库原封印 `df014c02…` 在本轮「先起 8767 再跑 smoke」时被 worker/连接写漂；无备份。新基线见上。

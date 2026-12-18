# 变体双行 + 按产品聚合验收清单

基线正式库 SHA256：`52364be609899764706528843ce804b1dc250460d29d1f7fc0d0089aeb6b9905`

## 自动化

- [x] `python -m pytest tests -q` → 76 passed
- [x] `python scripts/accept_browser.py` → `ACCEPT_BROWSER_OK`（连跑 2 次）
- [x] 报告含 `prod_sha256` 等于基线；`prod_db_unchanged=true`
- [x] 截图目录 `data/accept-artifacts/`：
  - `board-1280-dual-line.png`
  - `board-1280-drawer-ladder.png`
  - `board-1280-product-view.png`（fixture 多为单规格时无 fold 图属预期）
  - `board-2560-*.png` / `board-390-light.png`
  - `real-1280-dual-line.png` / `real-1280-drawer-ladder.png` / `real-1280-product-*`
  - `entry-*`（底座壳截图视本机 `var/shell.html`）

## 手工抽检

- [ ] 顶栏始终「看板 / 管理」（即使 localStorage 曾为 en）
- [ ] SKU 行第二行 `variant_label`；抽屉同品梯队无筛选、完整梯队
- [ ] 聚合展开子行数 = 父行 `variant_count`（带当前 q/promo/available/kpi）
- [ ] 单规格产品无展开箭头，点击直开抽屉
- [ ] KPI / Insight 打开时强制回 SKU 视图
- [ ] `<1024` 切换「按产品聚合」卡片不报错

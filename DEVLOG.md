# 开发变更

## 2026-12-20T12:25:00Z

后台晚间走查根因：矮屏策略改 body 抽屉并保住任务列表高度；窄屏项目改按钮菜单并核对点击命中；站点加载/空/错分开并合并 `/sites`；启动加超时；任务结论去重，未知站数不标成功；后端改返回代码，顶栏跟随语言且切语言不整页重建；关于面板按打开方式说明。验收改为真实数据行或确认空态。骨架仍在产品内。未提交。未切正式库，未开调度。新闻仓未改。

### 测试清单
- [x] `pytest` 88 绿
- [x] `accept_admin.py` `ACCEPT_ADMIN_OK`；`accept_browser.py` `ACCEPT_BROWSER_OK`
- [x] 正式库 SHA=`376B0976FC637CB9EB03741742510391BB5544CD34F9618F7724DE1B2B6AAE8B` 开始/结束一致
- [x] live `/api/health`：`db_is_production=false`，`worker_disabled=true`，`scheduler.registered=false`
- [x] 新闻阅读页大屏 `data-layout=wide` 不整页滚；390 `data-layout=narrow` 可纵向滚动、无横向溢出

## 2026-12-20T12:40:00Z

后台 Top 6：搜索框不再随输入重建；启动/切页失败先挂顶栏再给中文错误和重试。产品内 `page-frame` 接管四页骨架，任务明细插入同一滚动区。1024–1279 藏次要列。任务无明细时成功/失败站点数为未知，无统计标「结果未知」。390 顶栏不再把品牌名竖排。底座只追加布局模式约定，骨架未搬进 `packages/shared-ui`。8767 仍挂拷贝库且 `SHOP_INTEL_DISABLE_WORKER=1`。未提交。未切正式库，未开调度。新闻仓未改。

### 测试清单
- [x] `pytest` 88 绿
- [x] `accept_admin.py` `ACCEPT_ADMIN_OK`；`accept_browser.py` `ACCEPT_BROWSER_OK`
- [x] 正式库 SHA=`376B0976FC637CB9EB03741742510391BB5544CD34F9618F7724DE1B2B6AAE8B` 开始/结束一致
- [x] live `/api/health`：`db_is_production=false`，`worker_disabled=true`，`scheduler.registered=false`
- [x] 新闻阅读页大屏 `data-layout=wide` 不整页滚；390 `data-layout=narrow` 可纵向滚动、无横向溢出

## 2026-12-19T16:19:32Z

Stage A：大屏站点表由 `.sites-table-wrap` 自己做表内滚动；今日只认当天业务日，更早落库只出现在「最近成功采集」并标明非逐站成功；无站点明细时失败数未知不写 0。启动不再覆盖 `platform-locale`。8767 仍挂拷贝库且 `SHOP_INTEL_DISABLE_WORKER=1`。未提交。未切正式库，未开调度。

### 测试清单
- [x] `pytest` 88 绿
- [x] `accept_admin.py` `ACCEPT_ADMIN_OK`；`accept_browser.py` `ACCEPT_BROWSER_OK`
- [x] 正式库 SHA=`376B0976FC637CB9EB03741742510391BB5544CD34F9618F7724DE1B2B6AAE8B` 开始/结束一致
- [x] live `/api/health`：`db_is_production=false`，`worker_disabled=true`，`scheduler.registered=false`

## 2026-12-19T10:45:00Z

Phase 1–3：采集防封与任务可观测；后台地址状态、抽屉化、站点清单导入导出、汇率逐币种来源；底座顶栏回写后 `VENDOR_OK`。`onboard_ess_sites.py` 仍 49 站。8767 已改挂拷贝库并 `SHOP_INTEL_DISABLE_WORKER=1`。未提交。

### 测试清单
- [x] `pytest` 86 绿
- [x] `accept_admin.py` `ACCEPT_ADMIN_OK`；`accept_browser.py` `ACCEPT_BROWSER_OK`
- [x] 正式库 SHA=`376B0976FC637CB9EB03741742510391BB5544CD34F9618F7724DE1B2B6AAE8B` 开始/结束一致
- [x] 新闻阅读页 `http://127.0.0.1:8765/var/board.html` 主题切换与 390 无横向溢出

## 2026-12-18T19:45:00Z

`d0bf83c` 实机补修：更多筛选 Portal（`body` + `position:fixed`）消除弹层裁切与筛选栏竖滚动；品牌列 `104px`；跨站 USD 原币不叠双行价；同品规格 `<=6` 不内滚；accept 断言筛选栏无竖滚 + 弹层完整可见；fixture accept 显式 `pop(DISABLE_WORKER)` 避免继承 8767 环境导致采空。

### 测试清单
- [x] `pytest` 79 绿；`accept_browser.py` ×2 `ACCEPT_BROWSER_OK`
- [x] 8767 runtime copy + `DISABLE_WORKER`；正式库 SHA=`52364be6…`

## 2026-12-18T19:30:00Z

产品级 UX/UI 根因重构（基线 `974cead`，ADR `0004-ux-table-drawer-filters`）：

- Phase A：`colgroup`+列宽变量；sticky 限定 `td.col-sku`；子行 `child-title-inner`；抽屉 sticky 头/单滚动/回退栈；梯队两行+过滤；跨站 L1/L2+`price_base`；`anomaly.js`；图表动态 `padL`/异常空态
- Phase B：`QueryFilter.market`∩regions；市场/国家拆分+更多筛选弹层+chips/命中数；默认在售优先+异常沉底；顶栏「汇率 MM-DD · USD」/账户 toast；390 KPI/筛选收起
- Phase C：admin 1880/表单卡 640/汇率中文/手工 rates 折叠/站点即时搜索/Jobs `.oh-card`；accept 像素+滚动态+市场筛选+390

### 测试清单
- [x] `pytest` 79 绿
- [x] `accept_browser.py` ×2 `ACCEPT_BROWSER_OK`；正式库 SHA=`52364be6…` 不变
- [x] 8767 runtime copy + `SHOP_INTEL_DISABLE_WORKER=1` 已重启
- 产品仓 `web/vendor/oh/topbar.js` 相对根仓有意差异（账户 toast / FX title）；本轮未改根仓

## 2026-12-18T18:55:00Z

补修聚合子行空文案（`Default Title` / 与标题坍缩导致 `variant_label=""` 时回退 `title（sku）` / `默认规格 · sku`）；SKU 列 `clamp(132px,14%,220px)`；站点列 62px；价格/变幅/折扣表头右对齐；accept 增加 thead 不截断与子行非空断言。

### 测试清单
- [x] `pytest` 76 绿；`accept_browser` ×2 ACCEPT_BROWSER_OK
- [x] 8767 runtime copy + `DISABLE_WORKER` 已重启；正式库 SHA=`52364be6…`

## 2026-12-18T18:45:00Z

表格排版根因修：去掉 `tr/td` 固定 `height` 裁切；双行 padding/层级（主名 13.5 / 规格副行 11.5）；聚合列改为 `SKU / 规格`，区间价单币种前缀、状态 `N 可售 · M 缺`；`thead` sticky 用不透明 `--si-thead-bg`。accept 补标题垂直裁切、数值列水平裁切、明暗 sticky 穿透断言。

### 测试清单
- [x] `pytest` 76 绿
- [x] `accept_browser.py` ×2 ACCEPT_BROWSER_OK；刷新 `real-1280-*`；正式库 SHA=`52364be6…`
- [x] 8767 runtime copy + `DISABLE_WORKER` 已重启

## 2026-12-18T18:10:00Z

`2c005ca` 验收快修：`#list-view-seg` 去掉密度图标 32×32 裁切（`.list-view-seg` + chrome 覆盖）；accept 增加按钮不溢出断言，并重拍 `shell-file-rail` / `shell-8780-rail` 与 `real-1280-*`。8767 改用 runtime copy + `SHOP_INTEL_DISABLE_WORKER=1` 重启，正式库 SHA 零漂移。

### 测试清单
- [x] `pytest` 76 绿
- [x] `accept_browser.py` ACCEPT_BROWSER_OK；`shell-*-rail.png` / `real-1280-*` 时间戳更新
- [x] `GET /api/projects/ess/skus?limit=50` 含 `product_id` + 非空 `variant_label`；`group_by=product` 200 + `products[]`
- [x] 正式库 SHA=`52364be6…` 不变

## 2026-12-18T17:55:00Z

变体双行 + 按产品聚合 + 六项边界落地（产品仓 ADR `0003`；无根仓提交）。

- `variant_label` 权威模块；`/skus`、detail、variants 下发；搜索含 `option_values`
- `group_by=product` + `/products/{id}/variants`（展开透传筛选；抽屉梯队不传；>15 置顶当前规格）
- 表双行 / `variant-ladder` / `view_mode` 切换与 sort 映射；390 卡片兼容 `products[]`
- 顶栏视图段固定「看板 / 管理」；启动清 stale `platform-locale` / legacy en
- `SHOP_INTEL_DISABLE_WORKER`；accept 正式库 SHA=`52364be6…` 硬失败；实数截图走 runtime copy
- 本轮不动 `cache.py`、不改底座

### 测试清单
- [x] `pytest` 76 绿（含 `test_variant_label` / `test_product_group`）
- [x] `accept_browser.py` ×2 ACCEPT_BROWSER_OK；正式库 SHA=`52364be6…` 不变
- [x] 截图：`board-1280-dual-line`、`*-drawer-ladder`、`*-product-view`、`real-1280-*`、390/2560

## 2026-12-18T09:10:00Z

方案 B 根因返工：双层 `.oh-card` 画布（KPI+异动同行 / 筛选+表+分页）；双图标密度胶囊；表 `table-layout:fixed` + 产品列吸余宽；抽屉 `top:48`；曲线 gutter 标签；欧洲含 IE；`_region_facets` 清空 `site_ids`；`index.html`/`entry.template.html` 同 iframe 探活直连 8767；vendor 对齐根仓 `0fd6c41`；accept 覆盖 1280/2560/390 + entry 在线/降级。

**正式库 SHA 事故（事实）**：本轮验收前重启 `python -m app.main` 时 worker/连接写动了 `data/shop_intel.sqlite3`，封印哈希漂移。原 `df014c025470e1ea25dc335e14d7532a9026c6c704846bdd98bb17ea5c7d0aad` → 现 `52364be609899764706528843ce804b1dc250460d29d1f7fc0d0089aeb6b9905`。无可用备份回滚；后续 8767 改用 runtime copy（`data/accept-artifacts/shop_intel.runtime-copy.sqlite3`）避免再写正式库。accept/smoke 期间正式库未再变化。

### 测试清单
- [x] 根仓 Phase1 已提交 `0fd6c41`；`sync_oh_vendor.py --check` VENDOR_OK
- [x] `write_shell.py` 刷新 `var/shell.html`；`check_products.py` 2 enabled
- [x] `pytest` 69 绿（含 region/IE/site 分面）
- [x] `smoke_collect.py` SMOKE_OK（PROD_DB_UNCHANGED，8767 停机时）
- [x] `accept_browser.py` ×2 ACCEPT_BROWSER_OK（`prod_sha_drift=true` 已打印）
- [x] 截图自审：`data/accept-artifacts/board-1280-*.png`、`board-2560-*.png`、`board-390-light.png`、`entry-*-*.png`、`shell-*-*.png`

## 2026-12-18T08:22:59Z

方案 B：同页 oh-topbar（无 iframe / 无产品侧栏）；vendor sync `--check`；viewport-fit@1024；KPI 微卡 + 异动 fixed 浮层；筛选含 region 级联；表头排序 aria-sort；密度切换；`--si-*` 映射 adopted tokens + `color-scheme`；`QueryFilter.regions` / facets / `sku_detail.prev_price`；Admin 返回 `/web/shell/?view=board`；`accept_browser` 断言重写。正式库 SHA256 未变。

### 测试清单
- [x] `pytest` 68 绿（含 `test_region_filter`）
- [x] `scripts/sync_oh_vendor.py --check` VENDOR_OK
- [x] `bench_board_query.py` 2d + `--days 30` BENCH_OK（p95≈247 / 244 ≤300）
- [x] `http_skus_bench.py` HTTP_BENCH_OK（p95_max≈105）
- [x] `smoke_collect.py` SMOKE_OK（PROD_DB_UNCHANGED）
- [x] `accept_browser.py` ×2 ACCEPT_BROWSER_OK
- [x] 正式库 SHA256=`df014c025470e1ea25dc335e14d7532a9026c6c704846bdd98bb17ea5c7d0aad` 与实施前一致

## 2026-12-18T06:55:00Z

六项产品级收口（M1–M6，基线 `1dfb2ef`）：滚动契约仅 `data-host=app|export|shell`；Admin 汇率工具上移、sites 表随内容增长。Insight 默认摘要条 + flex 圆点；表列站点/价格零截断/日变幅%；抽屉图外链事件金额/跨站按站折叠/遮罩焦点。KPI↔promo、筛选芯片、`si:state|layout|navigate`、insight 跟筛选、抽屉游标。Shell 壳内 view 路由 + SVG 侧栏 + 窄屏 Modal；Admin `host=shell` 去双顶栏。方案 C `kpi_new`（站点基线日）；`formatDeltaPct`；Jobs 中文/耗时/scheduler；`idx_variants_project_sku` 幂等。正式库 SHA256 未变。

### 测试清单
- [x] `pytest` 64 绿（含 scheme C / formatDeltaPct）
- [x] `bench_board_query.py` 2d + `--days 30` BENCH_OK（P95≈160）
- [x] `http_skus_bench.py --rounds 9` HTTP_BENCH_OK（P95_max≈160）
- [x] `smoke_collect.py` SMOKE_OK（PROD_DB_UNCHANGED）
- [x] `accept_browser.py` ×2 ACCEPT_BROWSER_OK
- [x] 正式库 SHA256=`df014c02…` size=45985792 与实施前一致

## 2026-12-18T03:51:44Z

精准收口（M1–M4，基线 `0f52f38`）：Shell 外层 `layout=desktop|narrow` 透传；窄屏自然纵滚 / 桌面单屏；1280 filter 无横溢；rail 仅 matchMedia。`variant_latest.prev_*`/`delta_native` 写时落库 + 幂等回填；`/skus` 延迟物化；`Depends(get_repo)` + `check_same_thread=False`；overview KPI 走写时 delta。form 默认 None、新建 classify；`state-banner[hidden]`、Insight `•` 对齐。正式库仅 ALTER+prev 回填（20332 / prev 10244 / excluded 296 / form 40·7·2 / next_run=2026-12-19T06:00+08）。

### 测试清单
- [x] `pytest` 62 绿
- [x] `bench_board_query.py` 2d + `--days 30` BENCH_OK（P95≤216）
- [x] `backfill_variant_prev.py` dry-run + `--apply-prod`
- [x] `http_skus_bench.py --rounds 9` HTTP_BENCH_OK（P95_max≈155）
- [x] `smoke_collect.py` SMOKE_OK（PROD_DB_UNCHANGED）
- [x] `accept_browser.py` ×2 ACCEPT_BROWSER_OK
- [x] 截图 `data/accept-artifacts/seal-1440-shell.png`、`seal-390-first.png`、`seal-390-scrolled-sku.png`

## 2026-12-17T14:50:00Z

49 站后收口（M1–M5）：窄屏 Shell 默认 `rail-collapsed`；`/skus` 单次物化 + 60 日窗口 prev（天数少于 2 则短路）+ 索引，`bench_board_query` 全路径 P95≤250；`host=shell` 单 header / 筛一行 / 分页贴底 / `formatDateTime` 上海时区；Admin 分段计数与窄屏卡片；`upsert_site` 幂等保留 region/currency，`classify_site_url` www→US 及 www+ccTLD；`backfill_site_meta` 正式库 49 region / currency 回填且不清空。验收：pytest 60；smoke + accept×2 `PROD_DB_UNCHANGED`；HTTP 清洁跑 P95_max≈242ms；`next_run=2026-12-18T06:00+08`；变体 20332 / excluded 296 不变。截图与 HTTP 表见 `data/accept-artifacts/`（gitignore）。

### 测试清单
- [x] `pytest` 全绿（60）
- [x] `python scripts/bench_board_query.py` BENCH_OK
- [x] `python scripts/smoke_collect.py` SMOKE_OK
- [x] `python scripts/accept_browser.py` ×2 ACCEPT_BROWSER_OK
- [x] `python scripts/http_skus_bench.py` 清洁跑 ≤250（负载下可能抖动）
- [x] 正式库 region 全非空；re-batch 不清空；scheduler next_run 未改

## 2026-12-17T13:55:00Z

Admin 49 站纳管收口（M1–M5）：discovery hreflang/ccTLD；FX `resolve_for_project` 逐币种 `manual→frankfurter→local`；`batch-action` + `probe` job + Round-Robin + `progress_json`；Admin 48px 快捷栏 + 高密度表 + 抽屉入站；Board `<optgroup>` 级联 + `project_id` 互跳；analytics `WITH fx(rate_to_base, rate_to_usd)` + 20k bench P95≤250ms；`onboard_ess_sites.py` 默认只探非 pass。验收：pytest 58；smoke + accept×2 `PROD_DB_UNCHANGED`；正式 ess **49 pass/enabled · 20332 变体**；overview≈96ms / skus≈231ms；scheduler `next_run=2026-12-18T06:00+08:00`。upsert 幂等保留既有 enabled/probe。

## 2026-12-17T13:20:00Z

切片 2 收口修复：去掉占位价 `^9+$` 误杀；缺汇率安全降级；抽屉上下条跨页 + 键盘守卫；趋势图三态；排序异常垫底稳定破平；768 表卡互斥；站点可读名；Admin 汇率表；Shell `?project_id=`。pytest 53；smoke + accept×2 OK；正式 ess overview `excluded_anomaly_count=13`（4 站 / 2466 变体），未污染正式库。

## 2026-12-17T12:50:51Z

切片 2 落地：`fx/`（Frankfurter/local/manual + `/api/fx` + 日切 sync）、`analytics/`（PricingPolicy + overview/skus/detail + 原币 delta + Disjunctive KPI）、jobs seen 迁移、Admin 四 Tab、Board/Shell ES 组件（URL/Abort/export）。pytest 52；smoke + accept×2 均 `PROD_DB_UNCHANGED`。底座未改。

测试清单：pytest/smoke/accept×2 已过；正式 `ess` 目视（异常角标/基准币排序/抽屉/Admin/seen）待本机正式服务点验。

## 2026-12-17T12:10:00Z

切片 1 彻底收口：smoke/accept 默认临时库零污染；accept 去掉 UI 硬编码等待；`delete_site` 外键安全删除；正式库重建后经 API 四品牌全量采集（Jackery/Anker/EcoFlow/BLUETTI），Anker 占位价原样入库。

## 2026-12-17T11:35:00Z

切片 1 最终收口：探测改为主源契约+meta 币种硬门禁+.js 交叉核验（`js_json_100x` / `products_json_verified`）；Admin 渲染序号抗竞态与错误条；accept_browser 临时库/端口隔离并连续 3 次 OK；worker `partial`；first_seen_at COALESCE 回填；正式库清理；四品牌真站冒烟（Jackery/Anker SOLIX/EcoFlow/BLUETTI）SMOKE_OK。

## 2026-12-17T11:05:57Z

切片 1 复核修复：admin fetch 语法 + HTML 转义；`SHOP_INTEL_DB_PATH` 测试库隔离；probe 三态 pass/fail/pending（429→pending，删 ratio≈1 伪 pass，.js 404→JSON-LD/og 第二校验）；去掉 Keychron 伪造 pass；Board 分页与 390 卡片价；schema 索引/first_seen_at/prev_price/daily.compare_at_price；0 元不计 daily 最低价。pytest 29 绿；真站 Jackery+Anker SOLIX 当前 .js 429 如实 pending；Playwright 四视口 ACCEPT_BROWSER_OK。

## 2026-12-17T10:00:10Z

落地垂直切片 1：discovery/collectors/storage/api/web + worker/scheduler；raw `.json.gz`；pytest 23 绿；fixture×100 冒烟 + Keychron 真站 products.json 落库；服务 `127.0.0.1:8767` 验收。切片 2 / 底座回写仅里程碑。

## 2026-12-17T09:34:42Z

冻结示意图顶栏为 56px 单行（tokens 本产品独立）；后台同款收紧；边界标签改右上避免压文案。PRD/architecture 小增补站点发现与路径前缀 `base_url`。写出第一个垂直切片计划 `docs/plans/2026-12-17-vertical-slice-collect-store.md`。本轮仍不写业务代码。

## 2026-12-17T09:17:55Z

定点修复布局示意图：独立/外发单列网格消白屏；抽屉改为 fixed；筛选后上下条与动态 KPI/时间窗；后台按项目切换样本；品牌根域名识别多站点勾选流；项目切换时重置看板筛选。仍只改示意图。

## 2026-12-17T08:54:33Z

重做一期布局示意图：纳入底座侧栏宿主态、顶栏 shell、后台顶 Tab、BoardCore 共用渲染、SKU 右侧抽屉、15 行列表内滚与 390 卡片零裁切；新增产品内 `tokens.css`。仍不写业务后端。

## 2026-12-17T07:58:05Z

新增一期关键页面布局示意图（`docs/layout/phase1-wireframes.html`）。只画 shell / board / admin 解耦边界与信息密度，不写业务代码、不接 API。

## 2026-12-17T07:30:00Z

挂上可离线打开的入口说明页。服务、API 和数据库未启用。展示名从 `manifest.json` 写入侧栏名和这一页的标题。

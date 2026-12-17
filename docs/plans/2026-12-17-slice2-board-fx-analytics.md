
# shop-intel 垂直切片 2 实施方案

> 基线：`products/shop-intel` @ `f7082b8`；正式库已有 `ess` 四品牌约 1176 商品 / 2466 变体。  
> 红线：测试三件套零污染正式 `data/`；不改底座仓；扩展 [tests/test_import_boundaries.py](products/shop-intel/tests/test_import_boundaries.py)。  
> 触发底座回写：仍按 [docs/milestones-slice2-and-base.md](products/shop-intel/docs/milestones-slice2-and-base.md)，真站定时稳跑 ≥1 业务日后再另开任务。

## 0. 依赖方向（硬约束）

```mermaid
flowchart TB
  web[web ES modules] --> api[api FastAPI]
  api --> analytics[analytics]
  api --> fx[fx]
  api --> disco[discovery]
  api --> storage[storage Repository]
  analytics --> storage
  analytics --> fx
  fx --> storage
  worker[app worker scheduler] --> collectors
  worker --> storage
  worker --> fx
  collectors -.->|forbid sqlite Repository| x1[no]
  api -.->|forbid httpx requests urllib| x2[no]
  web_board[web/board] -.->|forbid import| web_shell[web/shell]
  web_board -.->|forbid import| web_admin[web/admin]
```

**`test_import_boundaries.py` 新增断言（实现时写入）：**
- `collectors/`：禁 `sqlite3|Repository|analytics|fx`（采集不碰语义/汇率）
- `api/`：禁 `httpx|requests|urllib`；禁直接拼业务 SQL（路由只调 `analytics`/`fx`/`storage`/`discovery`）
- `fx/`：禁 `Repository` 以外的业务写价；允许 `urllib`（仅 Provider 拉 Frankfurter）
- `analytics/`：禁 `httpx|requests|urllib`；禁写库（只读 `Repository` 查询接口或只读 conn 查询辅助）
- `web/board/**/*.js` 静态扫描：禁出现 `/web/shell/`、`/web/admin/`、`../shell`、`../admin` 路径字符串
- `storage/`：仍为唯一 `sqlite3` 写入口（`fx`/`analytics` 通过 Repository 或只读 query helper，不直接 `sqlite3.connect`）

---

## 1. 模块架构与文件清单

### 1.1 新增

| 路径 | 职责 |
|---|---|
| `fx/__init__.py` | 导出 `FxService`、`FxQuote` |
| `fx/types.py` | `FxQuote`、`FxSnapshot`（base、as_of、version、source、rates: dict[str,Decimal]） |
| `fx/providers/base.py` | `FxProvider` 协议：`fetch(base) -> FxSnapshot` |
| `fx/providers/frankfurter.py` | ECB 日更；超时/非 2xx → raise，由服务降级 |
| `fx/providers/local_fallback.py` | 读 `fx/data/fallback_rates.vYYYYMMDD.json` |
| `fx/data/fallback_rates.v20261217.json` | 版本化兜底：USD/EUR/GBP/CAD/AUD/JPY/CHF/CNY/HKD/KRW/SEK/NOK/DKK/PLN/NZD/MXN/SGD（对 USD） |
| `fx/convert.py` | `Decimal` 三角换算，`ROUND_HALF_UP`；同币种=1 |
| `fx/service.py` | 解析 `projects.fx_mode`：`manual` 优先人工表 → 否则最新 `frankfurter` → `local`；`sync_daily()`；读写经 `storage.repository` |
| `analytics/__init__.py` | 导出查询门面 |
| `analytics/policy.py` | `PricingPolicy`（`placeholder_usd_threshold=100_000`、全 9 占位、`zero_or_negative`、`is_valid_promo`） |
| `analytics/filters.py` | `QueryFilter`（days/brands/sites/price_min_max_base/q/promo/available/ever/kpi/sort/order/limit/offset/display_mode） |
| `analytics/query.py` | `BoardQueryService.overview()` / `.skus()` / `.sku_detail()`；生成参数化 `WITH fx(...)` CTE |
| `analytics/cross_site.py` | 同品跨站：同 `project_id` 其他站，优先非空 `sku`，否则 `handle`；返回匹配依据 |
| `api/fx.py` | `GET /api/fx`、`POST /api/fx/sync`、`PUT /api/projects/{id}/fx/manual` |
| `web/shared/tokens.css` | 自 `docs/layout/tokens.css` 拷贝并作为运行态唯一 tokens |
| `web/shared/dom.js` | `el/text/attr` 安全构造；禁止业务文本 `innerHTML` |
| `web/shared/api.js` | `AbortController` 通道：同 key 新请求 abort 旧请求 |
| `web/shared/url-state.py` → **`url-state.js`** | Query ↔ 状态双向同步 |
| `web/shared/components/*.js` | kpi-strip / insight-strip / filter-bar / data-table / sku-cards / price-chart / sku-drawer / pagination / state-banner |
| `fx/tests` 素材 | `tests/fixtures/fx/frankfurter_latest.json` |
| `docs/plans/2026-12-17-slice2-board-fx-analytics.md` | 本计划落盘副本（确认后写入，实施中不反复改口径） |

### 1.2 修改

| 路径 | 变更要点 |
|---|---|
| [storage/schema.sql](products/shop-intel/storage/schema.sql) + [storage/db.py](products/shop-intel/storage/db.py) | `jobs.products_seen`、`jobs.variants_seen` 幂等 `ALTER`；可选 `projects` 已有 `fx_mode/base_currency` 保持 |
| [storage/repository.py](products/shop-intel/storage/repository.py) | FX CRUD；`update_job` 写 seen；只读 list helpers 供 analytics（或 analytics 用只读 SQL builder + repo.conn） |
| [app/worker.py](products/shop-intel/app/worker.py) | 任务结束回写 `products_seen`/`variants_seen`（本 job 实际 upsert 计数） |
| [app/scheduler.py](products/shop-intel/app/scheduler.py) | 06:00 采集后追加 `FxService.sync_daily()`（或同日独立 06:05，计划定为 **同调度循环内先 sync FX 再 enqueue collect**，避免看板日切时无牌价） |
| [api/board.py](products/shop-intel/api/board.py) | `overview` + 扩展 `skus` + 扩展 detail `window` |
| [api/projects.py](products/shop-intel/api/projects.py) | `PATCH /{project_id}` |
| [api/sites.py](products/shop-intel/api/sites.py) | `PATCH` + `DELETE`（调既有 `delete_site`） |
| [api/jobs.py](products/shop-intel/api/jobs.py) | list 返回 seen 字段 |
| [app/main.py](products/shop-intel/app/main.py) | 挂载 `api.fx` |
| [web/board/index.html](products/shop-intel/web/board/index.html) | 改为加载 `board.js` + shared 组件；`host=export` 单列 |
| [web/shell/index.html](products/shop-intel/web/shell/index.html) | 可折叠侧栏 + 56px 顶栏；只向 board 传 `project_id` |
| [web/admin/index.html](products/shop-intel/web/admin/index.html) | 四 Tab 完整闭环 |
| [web/shared/chrome.css](products/shop-intel/web/shared/chrome.css) | 对齐 wireframe 大屏 100vh / 窄屏自然滚 |
| [web/shared/format.js](products/shop-intel/web/shared/format.js) | ÷100、原币/基准币、折扣率守卫 |
| [scripts/accept_browser.py](products/shop-intel/scripts/accept_browser.py) | 扩 E2E：KPI 分面、insight、drawer、export host、Admin 四 Tab；保持临时库 |
| [tests/test_import_boundaries.py](products/shop-intel/tests/test_import_boundaries.py) | 按上文规则扩展 |

### 1.3 API 契约（锁定）

**`GET /api/projects/{id}/overview`**  
Query：与列表共享的基础筛选（`days, brand, site_id, q, promo, available, ever_available, price_min, price_max`）——**不含** `kpi` 子筛选（Disjunctive）。  
Response：
```json
{
  "kpi": {"down":0,"up":0,"promo":0,"oos":0,"new":0,"avg_price_base":0,"min_price_base":0,"max_price_base":0},
  "insight": {"events":[], "brand_drops":[], "daily_avg_trend":[{"date":"","avg_base":0}]},
  "facets": {"brands":[{"value":"","count":0}], "sites":[{"value":"","count":0}]},
  "fx_meta": {"base":"USD","as_of":"","version":"","source":"frankfurter|local|manual"},
  "excluded_anomaly_count": 0
}
```

**`GET /api/projects/{id}/skus`**  
在 overview 筛选上增加：`kpi=down|up|promo|oos|new`、`sort=price|delta|discount|updated_at|first_seen_at`、`order=asc|desc`、`limit∈{50,100,200}`、`offset`、`display=native|base`。  
Response：`{ skus, total, limit, offset, fx_meta, excluded_anomaly_count }`；每行含 `variant_id`、原币价、基准折算价、`delta_native`、`anomaly_flags[]`、`is_valid_promo`。

**`GET /api/projects/{id}/skus/{variant_id}?window=7|30|90|all`**  
`daily`（原币 + base）、`events`、`cross_site[]`、`anomaly`、`raw_trace`（原值 compare_at 即使倒挂也返回）。

**Admin / FX：**  
`PATCH /api/projects/{id}`；`PATCH|DELETE .../sites/{site_id}`；`GET /api/fx`；`POST /api/fx/sync`；`PUT /api/projects/{id}/fx/manual`（body：`rates` map + 可选 `as_of`）。

---

## 2. 数据与 SQL 查询设计

### 2.1 幂等迁移
在 [storage/db.py](products/shop-intel/storage/db.py) 的 `_COLUMN_MIGRATIONS` 增加：
- `jobs.products_seen INTEGER`
- `jobs.variants_seen INTEGER`  
`init_db` 已有 `ALTER` 路径；正式库升级零丢数。Worker 在 `apply_page_batch` 累计后 `update_job(..., products_seen=, variants_seen=)`。

### 2.2 Constant-Currency + Disjunctive Facets

```mermaid
flowchart LR
  QF[QueryFilter] --> Overview[overview SQL]
  QF --> Skus[skus SQL]
  KPI[kpi subfilter] --> Skus
  FX[FxSnapshot CTE] --> Overview
  FX --> Skus
  Policy[PricingPolicy CASE] --> Overview
  Policy --> Skus
```

- **日变幅 `delta_native`**：`variant_latest.price` vs 同币种昨日 `variant_daily.min_effective_price`（或最近一日），**永不经汇率**。
- **跨币种排序 / 价格区间 / KPI 均价 / 趋势**：`price_base = price * rate_to_base`，rate 来自当前生效快照。
- **Disjunctive**：`overview` 的 KPI/facets **忽略** `kpi=`；`skus` **应用** `kpi=`。前端点 KPI 卡只改 URL `kpi` 并重拉 `/skus`，不重拉会丢掉其他卡计数的 overview（或 overview 缓存至筛选基础条件变化）。

### 2.3 `WITH fx` 参数化 CTE（示意）

```sql
WITH fx(currency, rate_to_base) AS (VALUES (?,?), (?,?))
SELECT ... ,
  CASE WHEN anomaly THEN NULL ELSE CAST(l.price AS REAL) * fx.rate_to_base END AS price_base,
  /* delta_native 仅用原币子查询 */
FROM variant_latest l
JOIN fx ON fx.currency = l.currency
WHERE project_id = ?
  AND (/* brands/sites/q/promo/available */)
  AND (price_base BETWEEN ? AND ? OR ? IS NULL)
ORDER BY price_base ASC
LIMIT ? OFFSET ?;
```

异常价 CASE（与 Python `PricingPolicy` 同源常量）：
- `price <= 0` → `zero_or_negative`
- `price * rate_to_usd >= threshold` 或 价格形态全 9（如 `999999999`）→ `placeholder_price`  
KPI 聚合 `AVG/MIN/MAX` 默认 `WHERE NOT anomaly`；同时 `COUNT` 异常记入 `excluded_anomaly_count`。

有效促销：`compare_at IS NOT NULL AND compare_at > price AND price > 0 AND NOT placeholder`。

单测：同一组 rates 下，CTE `price_base` 与 `fx.convert` 误差 `<= 1`（分，整数币）。

### 2.4 PricingPolicy 默认（项目可后续扩展配置；本期写死常量 + 可选 project JSON 预留列不做）

| 规则 | 默认 |
|---|---|
| `placeholder_usd_threshold` | 100000（USD 等值） |
| Anker `$9,999,999.99` | 命中 placeholder（11 条级） |
| JPY 正常主机价 | 不因「大整数」误杀（必须先折 USD） |
| 倒挂 compare_at | 保留原值；`is_valid_promo=false` |

---

## 3. 前端组件拓扑与状态流

```mermaid
flowchart TB
  shell[web/shell/index] --> boardEmbed[board iframe_or_embed]
  board[web/board/board.js] --> shared[web/shared/*]
  admin[web/admin/admin.js] --> shared
  shared --> apiJs[api.js AbortController]
  shared --> url[url-state.js]
  shared --> dom[dom.js]
  board --> kpi[kpi-strip]
  board --> insight[insight-strip]
  board --> filters[filter-bar]
  board --> table[data-table]
  board --> cards[sku-cards]
  board --> pager[pagination]
  board --> drawer[sku-drawer]
  drawer --> chart[price-chart SVG]
  board --> banner[state-banner]
```

**状态流：**
1. 解析 URL → `BoardState`（project、filters、kpi、sort、display、variant_id、insightCollapsed、days）
2. `api.js`：`overview` 与 `skus` 分通道 key；快速改筛时 abort 未完成请求
3. 写回 URL（`history.replaceState`）；抽屉开关同步 `variant_id`
4. 四态：`loading` 骨架 / `empty` / `error`（非破坏横幅+重试）/ `ready`
5. `host=export`：`body[data-host=export]` 单列 `minmax(0,1fr)`，隐藏壳侧栏依赖

**大屏 100vh 高度分配（1440/1920）：**

| 区域 | 高度策略 |
|---|---|
| 顶栏 chrome | 固定 56px |
| KPI strip | 内容高，flex:none |
| Insight（可折） | flex:none；折叠后 0 |
| Filter bar | flex:none |
| 表体 | `flex:1; min-height:0; overflow:auto`；`thead` sticky |
| 底部分页 | flex:none |
| 抽屉 | `position:fixed` 右栏，高度 `100vh`，内部自滚，不撑高 `documentElement` |

断言：`document.documentElement.scrollHeight <= window.innerHeight`（大屏）；390/768：`scrollWidth <= clientWidth`，允许纵向自然滚。

**图表：** `price-chart.js` 纯 SVG；1 个点画圆点+标注；多点折线；原价/划线双线；hover tooltip；随 `display=native|base` 切换序列。

---

## 4. 分阶段实施计划（M1–M5）

### M1 — fx 引擎 + 调度 + API 骨架
- 落地 `fx/`、兜底 JSON、Repository FX 读写、`/api/fx*`、scheduler 日更
- 退出：`pytest tests/test_fx_*.py` 全绿（Frankfurter fixture、断网→local、manual 覆盖、三角换算）；`api` 边界测试仍禁 urllib；临时库跑通 `POST /api/fx/sync`

### M2 — analytics + board API + jobs 迁移
- `PricingPolicy` + `QueryFilter` + `BoardQueryService`；`overview`/`skus`/`detail`；worker seen 字段
- 退出：用正式库只读拷贝到临时库的种子夹具（或 SQL fixture）覆盖：占位价、0 价、倒挂 compare_at、原币 delta 不随汇率改、CTE≤1 分、Disjunctive KPI；`PATCH/DELETE` 站点/项目单测；`init_db` 对旧库补列

### M3 — Admin 四 Tab 闭环
- 项目编辑/启停/基准币/fx_mode；站点启停/编辑/删除；汇率系统/手工/同步；任务列表展示 seen
- 退出：Admin Playwright 路径在 accept 中可点通四 Tab（仍临时库）

### M4 — Board/Shell 高保真组件化
- shared 组件 + board/shell 对齐 wireframe；URL 状态；AbortController；export host；四态
- 退出：手工对 1920/1440 目视 + 单测/静态边界；大屏高度 CSS 合入

### M5 — accept_browser 扩面 + 文档收口
- 扩展 accept：KPI 分面保留、insight 折叠与跳转抽屉、跨币种排序与异常角标、SVG 趋势、cross_site、URL 回放、export host、Admin 四 Tab；连续 2 次 `ACCEPT_BROWSER_OK` + `PROD_DB_UNCHANGED`
- 更新 `docs/milestones-slice2-and-base.md` 勾选切片 2 完成项；**不**改底座
- 退出：`pytest` 全绿；smoke/accept 绿且正式库指纹不变；产品仓清晰 commit

**实施顺序不可跳：** M1→M2→M3 可与 M4 前端并行到 API 契约冻结后；M5 最后。

---

## 5. 高风险点与防线

| 风险 | 防线 |
|---|---|
| 大屏高度塌陷 / 双滚动条 | CSS 锁定 `html,body,host{height:100%;overflow:hidden}`（仅 ≥1100px）；表体唯一内滚；accept 断言 `scrollHeight<=innerHeight` |
| Frankfurter 断网 / 缺币种 | Provider 超时；`FxService` 降级 local；manual 优先；缺 rate 的币种行：原币照常显示，`price_base=null`，排序沉底，fx_meta 标注缺失币种 |
| 外发 `host=export` 样式泄漏 | board 零引用 shell/admin；export 模式自带 tokens+chrome；accept 打开 export URL 断言无侧栏节点 |
| 老库平滑升级 | 仅 `ADD COLUMN IF NOT EXISTS` 风格迁移；accept/smoke 用临时新库；正式库升级脚本路径 = 服务启动 `init_db` |
| 测试污染正式库 | 三件套继续 `SHOP_INTEL_*` 临时目录 + 指纹断言；analytics 单测禁止默认连 `data/shop_intel.sqlite3` |
| 跨币种 SQL 注入 / 排序白名单 | `sort/order/limit` 白名单单测；CTE values 仅参数绑定 |
| KPI 点击导致其他卡归零 | overview 永不接收 `kpi`；前端分请求；accept 点「降价」后断言「涨价」计数仍 >0（在夹具数据下） |
| XSS | `dom.js` 文本节点；accept 对恶意 title fixture 断言无 script 执行（pageerror 为 0） |

---

## 6. 验收总清单（切片 2 Done）

1. `python -m pytest tests/ -v --tb=short` 全绿（含 fx/analytics/CRUD/migration/boundaries）  
2. `python scripts/smoke_collect.py` → `SMOKE_OK` + `prod_db_unchanged`  
3. `python scripts/accept_browser.py` 连续 2 次 → `ACCEPT_BROWSER_OK` + 扩面断言  
4. 正式服务 `ess`：overview KPI 已剔除异常价并显示角标；列表可按基准币排序；抽屉趋势/跨站/URL 回放可用；Admin 四 Tab 可用；任务行显示 seen  
5. 仅 `products/shop-intel` 提交；底座零 diff  

确认本计划后：先将正文落盘为 `docs/plans/2026-12-17-slice2-board-fx-analytics.md`，再按 M1→M5 实施。


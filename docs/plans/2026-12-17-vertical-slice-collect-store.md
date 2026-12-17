# shop-intel 采集落库全链路实施方案

> 依据：[PRD.md](products/shop-intel/PRD.md)、[docs/architecture.md](products/shop-intel/docs/architecture.md)、[docs/layout/phase1-wireframes.html](products/shop-intel/docs/layout/phase1-wireframes.html)、草稿 [docs/plans/2026-12-17-vertical-slice-collect-store.md](products/shop-intel/docs/plans/2026-12-17-vertical-slice-collect-store.md)、[ADR 0001](products/shop-intel/docs/adr/0001-python-sqlite-service-baseline.md)/[0002](products/shop-intel/docs/adr/0002-bypass-mount.md)。  
> 确认后：用本方案**覆盖更新**该切片草稿文件，再按阶段执行；本阶段**零底座仓改动**。

## 硬约束检查清单（每阶段末必跑）

| ID | 约束 | 检查方式 |
|---|---|---|
| C1 | 代码/数据仅在 `products/shop-intel/` | `git -C products/shop-intel status`；底座仓无本切片 diff |
| C2 | 四层目录：`discovery/` `collectors/` `storage/` `api/`+`web/` | 目录树对照 |
| C3 | collectors 禁 `sqlite3`/Repository | `rg "sqlite3|repository" collectors` 为空 |
| C4 | api 禁直接 HTTP 抓取 | `rg "httpx|requests|urllib" api` 为空（测试除外） |
| C5 | 老脚本只经 `collectors/price/` 纯函数适配 | 无 legacy 路径 import；无 Excel/CSV/.bat/cart |
| C6 | 官方字段名 + 价格×100 整数 + currency | schema + normalize 单测 |
| C7 | 主源契约 + 币种硬门禁 + .js 强交叉核验；三态 `pass\|fail\|pending`；未 pass 阻断写价 | 单测：meta 币种 / 缺币种 pending / JPY 格式 / .js 200 矛盾 fail / .js 429\|404 → `products_json_verified`；冒烟：非 pass 站三表无价格行 |
| C8 | `base_url` 保留路径前缀 | 单测拼接 `/us`/`/de` |
| C9 | 按页 generator → 每页 WAL 短事务 | worker 代码审 + 锁冲突冒烟 |
| C10 | raw 统一 `.json.gz`；默认保留 60 天；`.gitignore` 含 `data/` | 文件后缀 + 清理单测 + `git check-ignore -v data/` |

## 目标架构与数据流

```mermaid
flowchart LR
  Admin[web/admin] --> API[api FastAPI]
  Board[web/board] --> API
  Shell[web/shell] --> Board
  API --> Disco[discovery]
  API --> Repo[storage Repository]
  API --> Jobs[jobs table]
  Worker[app/worker] --> Jobs
  Worker --> Reg[collectors/registry]
  Reg --> Price[collectors/price]
  Reg --> Seo[collectors/seo stub]
  Price -->|page batches| Worker
  Worker -->|short WAL txn| Repo
  Price -->|json.gz| Raw[data/raw]
  Repo --> DB[(SQLite WAL)]
  Sched[Asia/Shanghai daily] --> Jobs
```

**目录落位（实现时创建，不提前空壳充数）：**

```
products/shop-intel/
  app/main.py, worker.py, scheduler.py
  discovery/root_domain.py
  collectors/registry.py, price/{http,normalize,probe,stream}.py, seo/stub.py
  storage/{db.py,schema.sql,repository.py,raw_store.py}
  api/{projects,sites,jobs,board}.py
  web/{shell,board,admin,shared}/
  data/          # gitignore
  scripts/smoke_collect.py
  tests/
  docs/plans/2026-12-17-vertical-slice-collect-store.md  # 确认后用本方案覆盖
```

**采集器契约（锁定）：**

- 输入 `CollectJob`：`job_id, project_id, site_id, base_url, mode, data_type, business_date, raw_dir`
- `PriceCollector.iter_pages(job) -> Iterator[PageBatch]`：每页含 `list[VariantPriceFact]` + 该页 `.json.gz` 路径
- `VariantPriceFact`：官方字段 + `price/compare_at_price` 为×100 整数 + `currency` + `raw_payload_path`
- Worker：`for batch in collector.iter_pages(job): repo.apply_price_facts(batch)`（一页一事务）
- SEO stub：任务状态「未执行」，零写价

**表最小集：** `projects` / `sites`(含 `base_url,form,probe_*`) / `products` / `variants` / `variant_latest` / `variant_events` / `variant_daily` / `jobs` / `fx_*` 占位。  
**幂等规则：** 同 `(variant, business_date)` 的 `variant_daily.min_effective_price` 取当日可售观察最低公开价；`ever_available` 一旦为真持久不回落；价格/可售未变不追加 `variant_events`。

**老脚本只读吸收（主脚本，忽略备份/工具/日志）：**

| 来源 | 吸收 | 明确舍弃 |
|---|---|---|
| `anker_solix_storefront_extractor.py` | UA/`Accept-Encoding`、429 熔断+有界退避、sitemap 补全、`.js` 可能返回 HTML 的坑 | Excel、单页 HTML offers 主路径、cart |
| `batch_jackery_analyzer.py` | `products.json?limit=250` 分页、`collections/all` 回退、URL 归一到 products.json | 批量分析报表、CSV |
| `jackery_shopify_scraper.py` | 市场→币种表、GraphQL 失败回退 products.json | GraphQL 主路径（一期不用）、Excel/CSV CLI |
| `jackery_final_cart_prices.py` + 使用指南/备注 | 无（仅知「加购价另链路」） | **全部** cart/add、.bat、XLSX 流水线 |

输出物：`docs/legacy-adapt-map.md`（可复用纯函数清单 / 舍弃项）。

---

## 阶段 1 — 核心开发（今日必达：真站采集落库闭环）

### S1-T0 覆盖计划文件 + 老脚本梳理
- **文件：** 更新 [docs/plans/2026-12-17-vertical-slice-collect-store.md](products/shop-intel/docs/plans/2026-12-17-vertical-slice-collect-store.md)；新建 `docs/legacy-adapt-map.md`；扩展 [.gitignore](products/shop-intel/.gitignore) 增加 `data/`
- **验证：** 清单含 C1–C10；legacy map 无 cart/Excel/.bat
- **通过：** 映射表评审通过后再写 collector

### S1-T1 存储 TDD + `.json.gz` raw
- **文件：** `storage/schema.sql` `storage/db.py` `storage/repository.py` `storage/raw_store.py`；`tests/test_repository_*.py` `tests/test_raw_store.py`
- **要点：** WAL+`PRAGMA`；`write_json_gz`/`read_json_gz`；`purge_raw(older_than_days=60)`；`apply_price_facts` 实现日汇总最低价幂等与 `ever_available`
- **验证：** `cd products/shop-intel && python -m pytest tests/test_repository_*.py tests/test_raw_store.py -v`
- **通过：** 同价二采只更新 daily 最低价逻辑正确且无新 event；过期 gz 被删

### S1-T2 Discovery + 手工录站
- **文件：** `discovery/root_domain.py`；`api/sites.py`；`tests/test_discovery_forms.py`
- **要点：** 解析首页 `hreflang`/区域切换链接 → 子域/路径前缀/独立域候选；`POST .../sites/discover` + `.../sites/batch` + 手工单条 `base_url`
- **验证：** `pytest tests/test_discovery_forms.py -v`
- **通过：** 同时产出子域与 `/us|/de` 形态；写入后 `base_url` 未剥路径

### S1-T3 探测（主源契约 + 币种硬门禁 + .js 强交叉核验）
- **文件：** `collectors/price/probe.py`；`collectors/price/normalize.py`；`tests/test_probe_ratio.py`
- **硬门禁（任一不过阻断写价）：**
  1. `{base}/products.json?limit=1` 合法 Shopify `products[].variants[].price`；
  2. 币种非空：显式 `currency` 或 `{base}/meta.json`（严禁盲猜）；
  3. 按币种校验价格串（USD 等须 `"899.00"`；JPY 等允许整数/`.00`）；`Decimal(str)*100` 入库。
- **强交叉核验（Best-Effort，不伪造）：** `.js` 200 且约 100× → `js_json_100x`；`.js` 200 且单位矛盾 → **fail**；`.js` 429/404 且硬门禁过 → **pass** 记 `products_json_verified`（不伪造 100×）。
- **验证：** `pytest tests/test_probe_ratio.py -v`
- **通过：** 非 pass 站不写价；日常采集仅低频 `products.json?limit=250`，429 熔断

### S1-T4 Price 插件（流式）+ SEO stub + registry
- **文件：** `collectors/registry.py` `collectors/price/{http,normalize,stream}.py` `collectors/seo/stub.py`；`tests/test_normalize_prices.py` `tests/test_collector_contract.py`
- **要点：** 按页 `yield PageBatch`；normalize：`.js` 整数原样、`.json`×100；吸收 429 熔断/分页/collections 回退；**不** import storage
- **验证：** `pytest tests/test_normalize_prices.py tests/test_collector_contract.py -v`；`rg "sqlite3|repository" collectors` 空
- **通过：** C3/C5/C6；fixture 页可产出合法 Fact 列表

### S1-T5 Worker + 日调度 + FastAPI `:8767`
- **文件：** `app/main.py` `app/worker.py` `app/scheduler.py`；`api/{projects,sites,jobs,board}.py`；`requirements.txt`
- **要点：** 生命周期启 worker 子进程/线程领任务；一页一短事务；`zoneinfo Asia/Shanghai` 登记次日全量并暴露下次触发时间；绑定 `127.0.0.1:8767`
- **验证：** 启动后 `curl http://127.0.0.1:8767/api/health`；`GET` 调度信息含 `next_run`
- **通过：** 手动 `POST /api/jobs` 能跑完一站；SEO job 状态「未执行」

### S1-T6 最小前端联调（非视觉精修）
- **文件：** `web/admin/*` `web/board/*` `web/shell/*` `web/shared/format.js`（÷100）
- **要点：** Admin：发现/录站/探测/触发采集/任务表；Board：`project_id` 拉真实 SKU；顶栏对齐冻结 56px 结构即可，不做高保真
- **验证：** 浏览器走通「录站→探测→采集→看板有价」
- **通过：** 列表价来自 DB 非示意图假数据

### 今日优先检查点（按序）

1. S1-T1 绿 → 2. probe 单测绿 → 3. 真站 Jackery 或 Anker 一站手动采集出 `.json.gz` → 4. 三表非空 → 5. `GET /api/projects/{id}/skus` 有价 → 6. 立刻二采验证 daily 幂等、events 不误报

---

## 阶段 2 — 自动化测试与真站冒烟

### S2-T1 pytest 矩阵
- **覆盖：** 存储幂等与关键品、`json.gz`+60 天清理、×100 正反例、路径前缀拼接、collector I/O、API 契约、import 边界（可做静态测试）
- **命令：** `python -m pytest tests/ -v --tb=short`
- **通过：** 全绿

### S2-T2 真站 E2E 冒烟
- **文件：** `scripts/smoke_collect.py`
- **样本：** ≥2 真实 Shopify 站（Jackery + Anker SOLIX），**至少 1 个带路径前缀** `base_url`
- **步骤：** 发现或录站 → probe pass → 手动采集 → 断言 `data/raw/**/*.json.gz` 可 `gzip -t`/Python 解压 → `variant_latest/events/daily` 非空 → skus API 真数据 → **立即二采**：daily 幂等、无价格变动则 events 不增
- **命令：** `python scripts/smoke_collect.py --project smoke-ess`
- **通过：** 脚本 exit 0；报告打印站点数/SKU 数/gz 数

### S2-T3 异常边界冒烟
- **用例：** (a) 强制 probe fail 站：无价格行、无脏 latest；(b) 单页 429/超时：有重试/熔断日志，job 标失败原因，同批其他站继续
- **通过：** 断言库状态与 job.status/reason

---

## 阶段 3 — 产品级全链路验收（Acceptance Gate）

### S3-T1 数据与运行态
- 杀进程重启后 DB/SKU 仍在；调度 API 返回已注册与 `next_run`（Asia/Shanghai）；并发读+按页写无持续 `database is locked`（可接受瞬时退避）
- **命令：** 重启后 `curl` skus + scheduler；可选压力脚本短跑

### S3-T2 真实浏览器多视口
- 服务 `127.0.0.1:8767`；视口 1920×1080 / 1440×900 / 1366×768 / 390×844
- **通过：** 大屏无多余外层滚动；390 可纵向滚、无右侧裁切；默认高度可见真实价格；控制台零报错；Admin/Board 核心闭环可点通

### S3-T3 架构与仓库自检
- 重跑 C1–C10；`git -C products/shop-intel status` 无 `data/`；仅在**产品独立仓**提交清晰 commit（不碰底座未提交改动）
- **通过：** 检查表全勾；产品仓 commit 存在

---

## 阶段 4 — 后续切片与底座回写（里程碑，本轮不执行）

| 里程碑 | 触发条件 | 内容 |
|---|---|---|
| 切片 2 | 阶段 3 Acceptance Gate 通过 | 高保真对齐 [phase1-wireframes.html](products/shop-intel/docs/layout/phase1-wireframes.html)+[tokens.css](products/shop-intel/docs/layout/tokens.css)；Frankfurter 日更+版本化兜底表；筛选/KPI/趋势完整化 |
| 底座回写 | 真站闭环稳定 ≥1 个完整业务日 | 按 ADR 0001/0002 回写底座 `docs/specs/product-architecture.md` 与底座 ADR：service 默认基线、挂载约定、新侧栏图标；**另开底座 ADR，不改宪法** |

---

## 执行纪律

- 确认本计划前：不写业务代码。
- 确认后：先覆盖更新切片草稿 md，再严格按 S1→S2→S3 顺序；S1 今日必达真站攒数。
- 任何「为方便」把 requests 放进 api、或 collector 写库 → 视为失败，当场改回。

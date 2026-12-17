---
name: "Admin站点纳管49站"
overview: "在 products/shop-intel（基线 ab802f9）升级 Admin 站点工作台（根域名发现+批量操作）、逐币种 FX 合并、品牌交错调度与 analytics 下推到 WITH fx CTE；再用正规 API+真实探测把门禁过的站点幂等纳入 ess（目标清单 49），不改底座、不污染正式库测试路径。"
todos:
  - id: "m1-disco-fx"
    content: "M1: discovery hreflang/ccTLD + FX resolve 时分层合并 + 兜底六币"
    status: completed
  - id: "m2-batch-probe"
    content: "M2: batch-action API + probe job + Round-Robin + variant_count"
    status: completed
  - id: "m3-admin-ui"
    content: "M3: Admin 渐进式站点工作台 + Board optgroup/互跳"
    status: completed
  - id: "m4-cte-perf"
    content: "M4: WITH fx(rate_to_base, rate_to_usd) CTE + 20k bench"
    status: completed
  - id: "m5-onboard-accept"
    content: "M5: ess 49 站纳管(保护既有4站) + accept×2 + commit"
    status: completed
isProject: false
---

# Admin 站点工作台 + 49 站纳管实施方案

> 基线：`products/shop-intel` @ `ab802f9`；正式库 `ess` 现 4 站 / 2466 变体。  
> 红线：测试三件套临时库零污染；不改 OHarness 底座；不伪造 probe pass；`/sites/batch` 幂等保留既有 4 站。  
> 计划落盘（确认后写入）：`docs/plans/2026-12-17-admin-sites-onboard-49.md`。

## 0. 现状与目标差距（事实）

| 能力 | 现状 | 本期目标 |
|---|---|---|
| Discover API | [`api/sites.py`](products/shop-intel/api/sites.py) `POST .../discover` + [`discovery/root_domain.py`](products/shop-intel/discovery/root_domain.py) 已有 hreflang/子路径 | Admin 接主通道；补绝对链入选、ccTLD/区域币种表、候选「已存在」标记 |
| Batch 入站 | `POST .../batch` 强制 `enabled=False` | UI 勾选入站；幂等 upsert；可选随后入队 `probe` job |
| 批量动作 | 仅单站 PATCH/DELETE/同步 probe | `POST .../sites/batch-action` + sticky bar |
| Probe 任务 | Jobs 仅 `price\|seo`；同步 `POST .../probe` | 新增 `data_type=probe` 后台任务 + 进度轮询 |
| FX | Frankfurter 整表影子覆盖 local | 逐币种 `manual → frankfurter → local`；补 BRL/CLP/NGN/SAR/PHP/ZAR |
| 调度 | 每项目一 job、站点顺序=列表序 | 按品牌 Round-Robin 交错；单站失败隔离（已有循环隔离，保留并加强排序） |
| Analytics | 全量 Python enrich + N+1 `_delta_native` | **默认采用 SQL `WITH fx` CTE + 批量昨日价 JOIN** 达标 P95≤250ms（20k）；采集/改汇率/改站点时失效进程内 overview 轻缓存作辅 |

```mermaid
flowchart TB
  adminUI[Admin Sites Workbench] --> discoverAPI[POST discover]
  adminUI --> batchAPI[POST batch]
  adminUI --> batchAct[POST batch-action]
  adminUI --> jobsAPI[POST jobs probe|price]
  discoverAPI --> disco[discovery root_domain]
  batchAct --> repo[storage Repository]
  jobsAPI --> worker[JobWorker]
  worker --> probe[probe_shopify_ratio]
  worker --> collectors[price collectors]
  scheduler[DailyScheduler 06 Shanghai] --> fxMerge[FxService layered merge]
  scheduler --> worker
  boardAPI[overview skus] --> analyticsCTE[BoardQueryService WITH fx CTE]
  analyticsCTE --> fxMerge
  analyticsCTE --> repo
```

---

## 1. M1 — Discovery 增强 + FX 逐币种合并

### 1.1 Discovery（[`discovery/root_domain.py`](products/shop-intel/discovery/root_domain.py)）

- 扩展 `REGION_CURRENCY`：补 `kr/br/cl/mx/ng/sa/ph/za/ie/es/it/nl/...` 及常见映射。
- 新增 `CCTLD_REGION`：`.uk/.au/.jp/.eu/.ca/.br/.de/...` → region/currency；`_classify` 在独立域/根域时用 TLD 回填。
- `discover_sites`：`REGION_LINK_RE` 匹配到的**绝对 URL**也 `add()`（今日只收 `/xx` 路径）。
- Discover 响应增强：API 侧对照 `repo.list_sites` 标注 `already_in_project: bool`（规范化 URL 相等即已存在）。
- 单测：hreflang 指向 `bluettipower.co.uk` / `.eu` / `.ca` 等跨国域能入候选；已存在 URL 标记 true。

### 1.2 FX 分层合并（[`fx/service.py`](products/shop-intel/fx/service.py) + fallback JSON）— **读取时合并**

- 新方法 `merge_snapshots(...)`：**按币种**优先级 `manual → frankfurter → local_fallback`；`source` 合成如 `frankfurter+fallback`；`fx_meta.fallback_currencies: string[]`。
- **`fx_rates` 表只存各提供方原始快照**（`sync_daily` 仍分别写入 frankfurter 或 local 原文，不写合成行）。
- **分层合并仅在 `FxService.resolve_for_project()`（及 `current_meta`）读取时执行**，避免污染历史快照语义。
- 更新 fallback JSON 补齐 **BRL/CLP/NGN/SAR/PHP/ZAR**（对 USD）。
- 单测：Frankfurter 无 CLP 时 resolve 后 CLP/NGN/SAR 仍来自 local；库内 frankfurter 行 rates 不含合成币种。

**退出**：`pytest tests/test_fx_*.py tests/test_discovery_*.py` 绿。

---

## 2. M2 — 批量 API + probe 后台任务 + Round-Robin

### 2.1 站点批量动作

新增 `POST /api/projects/{project_id}/sites/batch-action`（[`api/sites.py`](products/shop-intel/api/sites.py)）：

```json
{ "action": "enable|disable|delete", "site_ids": ["..."] }
→ { "succeeded": [...], "skipped": [{id, reason}], "failed": [...] }
```

- `enable`：仅 `probe_status=='pass'` 写入 enabled=1；非 pass → skipped。
- `disable`：enabled=0。
- `delete`：逐站 `repo.delete_site`（既有 FK 安全序）。
- **api 层禁止 urllib/httpx**（沿用边界测试）；探测仍走 worker/collector。

`GET .../sites` 扩展每站 `variant_count`（`COUNT` variants 或 latest by site_id，Repository 一次聚合查询）。

### 2.2 Jobs：`probe` 类型

- [`api/jobs.py`](products/shop-intel/api/jobs.py)：`data_type` pattern 扩为 `^(price|seo|probe)$`；已支持 `site_ids`。
- [`app/worker.py`](products/shop-intel/app/worker.py)：`data_type=="probe"` 分支 — 对 scope 内站点**交错排序后**逐站调用 `probe_shopify_ratio` + `update_site_probe`；单站异常记入 errors，不中断其余；进度字段复用 `products_seen`/`variants_seen` 语义改为「已探测数 / pass 数」或新增 `jobs.progress_json`（优先 **progress_json TEXT** 幂等迁移，避免语义污染）。
- 同步单站 `POST .../probe` 保留（Admin 单行快捷）。

### 2.3 Round-Robin（[`app/scheduler.py`](products/shop-intel/app/scheduler.py) + worker）

```python
def interleave_by_brand(sites: list[dict]) -> list[dict]:
    # buckets by brand → round-robin pop
```

- 日切 enqueue 前对 `site_ids` 交错；probe/price job 执行前再次交错（防手工入队连轰）。
- 单站 429/失败：本站记错并继续下一站（price 已有；probe 同等）。

**退出**：单测覆盖 batch-action 跳过非 pass、probe job 多站 partial、interleave 顺序断言、boundaries。

---

## 3. M3 — Admin 渐进式站点工作台 + Board 旅程

### 3.1 Admin（[`web/admin/`](products/shop-intel/web/admin/)）— **拒绝表单堆满首屏**

- `web/admin/sites-workbench.js` + `admin.js` 挂载。
- **默认视图**：高密度站点管理表占 **≥75% 视口**（主角）。
- **顶部仅 48px 紧凑快捷栏**：`[品牌名] [根域名] [识别旗下站点]` + 次级按钮 `[+ 批量粘贴 / 手工添加]`。
- 点「识别旗下站点」后才**就地展开**候选勾选面板（已存在灰置 → 批量加入 / 加入并后台探测）。
- 「批量粘贴 URL / 手工单站」收入**弹窗或侧抽屉**，不占默认首屏。
- 分段筛选 + 表 + sticky Batch Bar（探测/启用/停用/采集/删除）同前；**切筛选清空勾选**。

### 3.2 Board 站点体验与双向旅程

- Board 站点筛选：按品牌 `<optgroup>` 分组；选中品牌后**级联过滤**站点选项。
- Board ↔ Admin 互跳链接全程透传 `project_id`（`/web/admin/?project_id=`、`/web/board/?project_id=`、shell 外链一致）。

**退出**：accept 覆盖紧凑栏/展开发现/抽屉入站；Board optgroup + 互跳。

---

## 4. M4 — Analytics 20k P95≤250ms（锁定 CTE 方案）

**默认方案（本计划锁定）**：overview/skus 主路径改为参数化

```sql
WITH fx(currency, rate_to_base, rate_to_usd) AS (VALUES (?,?,?), ...)
```

- **占位价阈值恒定用 `rate_to_usd`** 判断（`price * rate_to_usd / 100 >= 100000`）；切换项目 `base_currency=JPY` 等不误杀。
- **`rate_to_usd IS NULL` 时安全放行**（不判 placeholder）。
- `price_base = price * rate_to_base`；零价 `price<=0`；无 all-nines。
- 价格区间、kpi、sort/limit/offset 下推；昨日原币 delta 用批量 `LEFT JOIN` 消灭 N+1。

辅：进程内 `project_id+filter_key → overview` 短 TTL 缓存；在 `apply_page_batch` 成功、FX sync/manual、site enable/delete 时 `invalidate`。

**实测方案（写入 accept/脚本，临时库）**

1. `scripts/bench_board_query.py`：临时库种子 **20_000** 变体（多币种+异常价），冷/热各跑 overview+skus≥20 次，打印 p50/p95；断言 p95≤250ms。
2. 正式 `ess` 纳管后：对运行中 `8767` 只读 `time` GET overview/skus，记入汇报（不写库）。

**退出**：bench 脚本 CI/本地可跑绿；既有 analytics 单测仍绿。

---

## 5. M5 — 49 站纳管 + 验收收口

### 5.1 纳管操作（正式库，仅正规 API）

运维脚本 `scripts/onboard_ess_sites.py`（**显式要求确认 flag** 如 `--apply-prod`；默认 dry-run）：

1. 确保项目 `ess` 存在。
2. 按品牌调用 discover 核对清单外额外站 → 打印 diff。
3. `POST .../batch` 幂等加入用户给出的 49 URL（已存在 4 站不变不覆盖历史）。
4. `POST /api/jobs` `probe` **默认仅对新入站或尚未 `probe_status==pass` 的站点**执行，**保护既有已跑通的 4 站**，避免偶发 429 干扰；可选 `--reprobe-all` 才全量重探。
5. `batch-action enable` 仅 pass。
6. 汇报：pass 启用数、fail/pending 明细（url+reason）、变体总数（enable 后可再入队一次 price 全量或等待次日 06:00；**本期允许一次手动全量 price job** 以便验收变体规模，仍经 worker 门禁）。
7. 确认 scheduler `next_run` 指向次日上海 06:00，且 enqueue 使用交错 site_ids。

清单即用户给出的 BLUETTI17 + EcoFlow17 + Jackery9 + Anker6；URL 一律 `normalize_base_url`。

### 5.2 验收清单（Done）

1. `pytest` 全绿：FX 分层、hreflang/ccTLD、batch-action、interleave、probe job、boundaries、analytics CTE/排序异常垫底。
2. `smoke_collect.py` → `SMOKE_OK` + `PROD_DB_UNCHANGED`。
3. `accept_browser.py`×2 → `ACCEPT_BROWSER_OK` + `PROD_DB_UNCHANGED`；扩面：根域发现勾选入站、批量粘贴、分段筛选清空勾选、批量探测进度、启用跳过 Toast、删除确认、4 视口零横溢；仍禁 `wait_for_timeout`。
4. 正式 `ess`：站点纳管与探测完成；汇报 pass/fail、变体数、overview/skus 耗时（≤250ms 目标；ess 当前~2.5k 应远低于阈值，20k 以 bench 为准）；日切注册确认。
5. 仅产品仓 commit；底座零 diff。

### 5.3 明确不在本期

- OHarness 底座回写 / 侧栏图标（触发：`2026-12-18 06:00` 起稳跑 ≥1 业务日后另开任务，见 [`docs/milestones-slice2-and-base.md`](products/shop-intel/docs/milestones-slice2-and-base.md)）。
- 伪造 probe pass、手改正式库 SQLite。

---

## 6. 实施顺序

`M1 → M2 → M3`（M3 依赖 M2 契约）→ `M4`（可与 M3 后半并行）→ `M5` 纳管与双次 accept。

## 7. 风险与防线

| 风险 | 防线 |
|---|---|
| Discover 漏站/多站 | 清单脚本 dry-run diff；fail 站保留 enabled=0 |
| 批量误删/误启 | 筛选切换清空勾选；删除二次确认；enable 仅 pass |
| 49 站 429 | 品牌 Round-Robin + 单站熔断隔离；probe/price 分 job 可重试 |
| Frankfurter 缺拉美/非洲币 | 逐币种 fallback 合并 + 新兜底币种 |
| 20k 超时 | CTE+批量 delta；bench 门禁；overview 轻缓存失效点齐全 |
| 测试污染正式库 | 三件套临时路径；onboard 脚本与 accept 分离；指纹断言 |
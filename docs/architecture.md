# 架构说明：shop-intel

- 状态：已确认（G3）
- 跨会话草稿：`.oharness/drafts/shop-intel/docs/architecture.md`
- 正式落盘：`products/shop-intel/docs/architecture.md`
- 依据：已冻结 PRD；底座 `CONSTITUTION.md`、`docs/specs/product-architecture.md`、`docs/specs/product-mount.md` 当前版

## 1. 范围

shop-intel 是纯新建的 service 产品。一期在本机为你本人采集竞品 Shopify 站点的公开价格，并按项目查看异动、趋势和溯源。

本说明只定结构和选型。功能范围只在 `PRD.md`。G4 只挂一张可离线打开的薄静态入口。服务、API、数据库和采集在接入验收里标「未启用 / 未验证」。

## 2. 运行形态

- 形态：`service`
- 理由：建项目、改站点、改汇率、看探测、发起采集和看状态，都要在打开页面时完成。
- 宪法核对：`CONSTITUTION.md` 第 2 条已允许 `static` 与 `service` 并存。`docs/adr/0006-product-kickoff-and-dual-runtime.md` 把进程挂载留在独立 ADR，不写进宪法。本期不改宪法正文。账号后端仍未接通，标「未启用」。
- 底座还要决定的事：等本产品第一个垂直切片在本机跑通之后，再把已经验证的 service 默认基底和挂载口径写回 `docs/specs/product-architecture.md` 和底座 ADR。本期不改这两处。
- G4 能验证：产品根内的静态 `entry` 能单独离线打开，也能在壳的内容区打开；页上写明服务如何启动，以及服务不可用时读者看到什么。
- G4 标未启用 / 未验证：Uvicorn 进程、REST API、SQLite、采集子进程、汇率刷新、runtime 端口（缺省 `127.0.0.1:8768`）是否在听。侧栏能打开入口，不等于服务已接通。

## 3. 复杂度

- Tier：2
- 理由：有本机服务、持久数据、按日调度和页内操作。没有多用户，也没有消息队列。
- 升级条件：已经是 Tier 2。采集事务长到堵住页面写操作，或价格单位核对不过，都先按第 11 节止损，不因此换成 PostgreSQL。

## 4. 环境检测

- 已执行（2026-12-17，只读，未安装、未改配置）

| 项目 | 结果 | 未知时查看方法 |
|---|---|---|
| 操作系统 | Windows 11 家庭中文版 10.0.26300，64 位 | `Get-CimInstance Win32_OperatingSystem` |
| Python | `python` 为 3.11.9；标准库 `sqlite3` 为 3.45.1。裸 `py` 是 3.9.13，不使用 | `python -c "import sys,sqlite3; print(sys.executable, sqlite3.sqlite_version)"` |
| Node | v25.2.1。运行时不使用。前端零构建，不把 Node 当打包器 | `node --version` |
| Docker | 未安装 | `Get-Command docker` |
| 数据库 / 运行环境 | 无独立数据库服务，无 `psql`。使用 Python 自带 SQLite | 同上 |
| 底座仓库状态 | `master`。检测时已有与本产品无关的未提交改动，保持不动 | `git status -sb` |

本机临时库实验（文件已删）：WAL 下，未提交的写事务不挡住另一次读；第二次写在约 418 毫秒后得到 `database is locked`。

Frankfurter：`https://api.frankfurter.app/latest?from=USD` 无密钥返回成功，牌价日 `2026-12-16`，含 CNY、EUR、JPY，共 29 个币种。

## 5. 结构

操作者只执行一条启动命令。该命令拉起 Uvicorn，再由它拉起采集子进程。G4 尚未提供这条可执行命令。

模块：

- `web/board/`：单项目看板。只接收一个 `project_id`，只请求 `/api/projects/{project_id}/...`。不 import 切换壳和管理后台。
- `web/shell/`：多项目切换。选出 `project_id` 后交给看板。顶栏与看板控件合并为产品内 56px 单行 chrome（tokens 只写在本产品）。
- `web/admin/`：项目、站点、汇率、采集任务。
- `web/shared/`：格式化等无界面归属的函数。看板不能经由这里引用壳或后台。
- API：FastAPI 路由。路由里不写 SQL。
- `discovery`：站点发现。输入品牌根域名，产出多形态候选（子域名 / 子路径 / 独立区域域），供勾选写入站点表；不抓价格。与采集器解耦。
- `collectors`：可热插拔采集器插件。一期登记 `price` 实现与 `seo` 占位槽。调度只认登记契约，不 import 旧脚本内部。SEO 被调用时记为未执行。
- `storage`：唯一允许触达数据库驱动的层。Repository 抽象 + 标准 SQL。连接和 `PRAGMA` 只放在这里。

站点 `base_url`：存完整可请求前缀，允许路径前缀（例 `https://www.example.com/de`）。探测与采集的相对路径（`/products.json`、`/products/{handle}.js` 等）一律拼在该前缀之后，不得剥掉路径只留域名。

数据流：

1. 管理操作写入任务表。
2. 采集子进程领取任务，按页抓取、归一价格、短事务提交。原始载荷写入数据目录文件，库里只留路径。
3. 最新态表供列表和筛选。价格或可售变化才追加事件。每个业务日写入日汇总，价格未变也写当天一行。
4. 看板只读这些表的查询结果。折算在读出时按项目当前汇率模式计算，不写回原币种。

目录（服务实现时再落地；G4 不建空目录充数）：

- 展示名只写在 `manifest.json` 的 `display_name`。
- 静态入口由模板按该字段生成，浏览时不再请求配置。
- `product.json` 的 `name` 由同一次生成写成同一个展示名，供底座侧栏使用。`id` 保持 `shop-intel`。

静态 `entry`：`index.html`。离线说明页。服务未启用时，读者看到的就是这一页。

前端资源：零构建的静态文件，由 FastAPI 托管，不用 Python 拼业务 HTML，也不用 Node 打包。以后若加入图表等第三方库，文件放在产品目录内由本机托管，不引用外网 CDN。

## 6. 选型与备选

| 维度 | 选择 | 备选 | 为何不选备选 | ADR |
|---|---|---|---|---|
| 语言与 Web | Python 3.11、FastAPI、Uvicorn | 标准库 `http.server`；Node | 标准库不够承担 Tier 2。Node 会变成第二套运行时 | 0001 |
| 前端 | 零构建静态文件，三套入口 | 服务端模板；Node 打包 | 模板把看板和后台焊在一起。打包不利于按目录抽离，也把 Node 带进构建 | 0001 |
| 存储 | SQLite，WAL，Repository，标准 SQL | PostgreSQL；页面里直接调用 `sqlite3` | 本机没有数据库服务。业务直接写驱动后无法换库 | 0001 |
| 采集 | 子进程 + 任务表，短事务 | 消息队列；请求里同步采集 | 队列对本机单人是多余进程。同步采集会占住页面 | 0001 |
| 汇率 | 仓库内版本化兜底表；可选每日 Frankfurter；失败回退最近成功版本，再回退兜底表 | 只手写汇率；付费源 | 手写不能当系统默认。付费源要密钥 | 0001 |
| 挂载 | 壳只挂离线入口。操作走 runtime 端口，缺省 `127.0.0.1:8768` | 产品页再套一层 iframe；本期改 `shell.html` | 双层 iframe 已否决。本期不改底座壳 | 0002 |

- 是否偏离底座默认推荐基底：service 基底在底座文档里尚未写死。本方案把 Python 3.11 + SQLite + 产品自有进程写在产品 ADR 0001。本期不改 `docs/specs/product-architecture.md`。

价格入库：`price` 与 `compare_at_price` 为整数，数值等于主单位乘 100，并保存 `currency`。`/products/{handle}.js` 的整数原样入库。`/products.json` 的十进制字符串乘 100 后取整。展示时再除以 100。`.js` 的 `type` 写入列 `product_type`。`featured_image` 只存链接。

表和索引：

| 表 | 用途 | 索引 |
|---|---|---|
| 最新态 | 列表和筛选 | `(project_id, site_id)` |
| 变更事件 | 价格或可售变化才追加 | `(project_id, captured_at)` |
| 日汇总 | 趋势和当日最低公开价 | `(project_id, business_date)`、`(project_id, variant_id, business_date)` |

业务日按 `Asia/Shanghai`。`captured_at` 存 UTC。

采集运行配置只读 `collect_settings`（每日时刻、档位、错过整点是否补跑）。`jobs` 之外用 `job_site_runs` 记每站状态。HTTP 429 带 `Retry-After` 时该站延后，不阻塞后续站点。禁止用代码常量、未提交 diff 或历史 49 站脚本充当第二真源。

站点第一次探测时，用同一变体比较两个接口。比值不是约 100 时，该站点标为口径未确认，不写入价格列，也不进入每日全量。

## 7. 配置、密钥与 design tokens

- 配置分层：`manifest.json` 是展示名的唯一人工编辑处。`id` 与目录名保持 `shop-intel`。出厂默认可提交。本机覆盖放在不提交的本地配置。数据目录不提交。
- 展示名下发：侧栏名、离线入口标题、以后的看板和管理标题、浏览器标题，都使用这一份 `display_name`。页面源码和 Python 业务代码不写死展示名。离线入口在生成时写入，因为用文件方式打开时不能再请求配置。服务页面在运行时读取同一份 `manifest.json`。
- 密钥：一期没有密钥。Frankfurter 不使用密钥。日志不写原始载荷，也不写密钥。
- 绑定：代码默认读 `.oharness/runtime.json` 的 `products.shop-intel.port`，缺省 `127.0.0.1:8768`。要听其他地址必须改本机配置，并写明网络是受控的。
- design tokens：不参考。不抄数值。具体版面在 G4 通过、写业务前端之前，用示意图对齐。

## 8. 迁移差距（如有）

无旧项目。

- 策略与拍板记录：纯新建。
- 产品目录 git：采用默认独立 git 根。接入时 `git init`，不自动提交。
- 旧仓历史：无。

## 9. 壳适配

- 壳的 iframe 只加载产品根内的 `index.html`。产品页不画产品侧栏，不改侧栏结构。
- 单独打开入口时铺满自己的视口，不横向滚动。页面自己声明布局模式：大屏看板和后台项目页可以单屏不滚；站点、汇率、任务表由本页内部滚动区滚动；窄屏整页纵向滚动。后台采集策略用挂到 `body` 的右侧抽屉展开，任务列表保留表头加 3 行的最低高度；极端矮屏只允许任务页降级为整页滚动。
- 固定外观，界面中文。顶栏读取 `platform-theme`、`platform-locale`；启动不得覆盖用户已保存的语言偏好。
- AI 与双语预留：界面语言跟底座 `platform-locale`。本产品不建模型密钥页，不把密钥写入可提交树。内容翻译、领域 Prompt 和产品 AI 开关另阶段，未接底座 gateway 前标 reserved。归属见底座 [ADR 0009](../../../docs/adr/0009-system-settings-vs-product-settings.md)。
- 产品自己的浏览器存储键使用 `shop-intel-` 前缀。
- 控件带可访问名称。
- 服务未启动时，入口仍显示说明，不请求 `127.0.0.1`。

## 10. 底座条目对照

| 条目（名称 + 文档路径） | 是否适用 | 怎么满足 |
|---|---|---|
| 双形态，`CONSTITUTION.md` 第 2 条 | 适用 | 服务独立运行。挂载仍用现有 `product.json`。本期不改宪法 |
| 账号不接通，`CONSTITUTION.md` 第 5 条；`docs/playbooks/out-of-scope.md` | 适用 | 无登录。标「未启用」 |
| 默认技术栈，`docs/specs/product-architecture.md` | 适用 | service 基底未在底座写死。选择写在 ADR 0001。验证后再回写底座 |
| 薄静态入口，`docs/specs/product-mount.md` | 适用 | `entry` 为可离线打开的 `index.html`。浏览时不加载外网脚本 |
| 展示和运营分开，`docs/specs/product-architecture.md` | 适用 | 看板、切换壳、管理后台分目录。G4 尚未实现这三套页面 |
| 存储和导出分开，同上 | 适用 | 事实在 SQLite 和载荷文件。壳上的入口不连接数据库。服务实现前标未启用 |
| 登记式扩展，同上 | 适用 | 采集类型登记。未知类型只让该任务失败。SEO 登记为不执行 |
| 测试不访问外网，同上 | 适用 | 夹具测试。产品检查只读本地文件 |
| 运营入口只对本机开放，同上 | 适用 | 默认绑定 `127.0.0.1` |
| 壳与产品页，同上 | 适用 | 见第 9 节 |

## 11. 精简压测（Tier 0 跳过）

- 隐含前提与反例：
  1. WAL 能让采集和页面互不耽误。反例：未提交的写事务会让另一次写得到 `database is locked`。本机实验已看到读仍成功、写会失败。
  2. 两个 Shopify 接口的价格永远差 100 倍。反例：`.js` 活样本尚未取到；零小数币种或异常站点会把历史写错。
  3. 进程只听本机就足够安全。反例：若启动参数改成 `0.0.0.0`，同一网络可以改任务并查看载荷。一期没有账号。
- 二阶影响：本期不改壳、不改新闻产品、不占用 8766。以后回写底座文档、或让侧栏直连服务，都另写底座 ADR。产品目录是独立 git 根，搬走不影响底座。
- 最大风险与止损：最大风险是错误的价格单位被写成完整趋势。止损是探测时做 100 倍核对，不过就停该站点。写事务不跨网络请求，按页提交。绑定默认锁在 `127.0.0.1`。

## 12. 风险与未决

- `.js` 与 `.json` 的活样本对照还没做成。止损规则已写上。
- 2–4 个真站的全量体积还没测。
- 侧栏图标名单目前只有 `news`。G4 先用这个已登记名字。等首个垂直切片跑通、回写底座 service 基底文档时，再补一个适合 shop-intel 的侧栏图标。这次不改底座。
- 系统默认汇率的兜底表内容，在实现汇率模块时按 Frankfurter 的币种集写入仓库。来源和回退规则已经定了。
- 关键页面布局在写业务前端之前另出示意图。

## 13. 脚手架约定

- 改展示名只改 `manifest.json` 的 `display_name`，然后运行 `python -B sync_display_name.py`。该命令重写 `product.json` 的 `name` 和 `index.html`。不要在 HTML、Python 或侧栏模板里另写展示名。
- `id` 和目录名保持 `shop-intel`，不随展示名改变。
- 离线入口、以后的看板和管理后台、浏览器标题，都使用这一份展示名。
- 前端第三方库放在产品目录内，用相对路径引用。禁止外网 CDN。
- 日常命令分开：打开 `index.html` 或壳，是看静态入口。启动 runtime 端口（缺省 `127.0.0.1:8768`）的命令在服务实现之前不存在，不能把「没有进程」说成服务已接通。

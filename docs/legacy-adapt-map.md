# 老脚本公开价能力适配映射

只读主脚本与说明；忽略日期备份、`備份\`、`工具\`、`运行日志\`。  
目标：只吸收公开价抓取实战经验，经 `collectors/price/` 纯函数适配；不耦合调度/存储/API。

## 可复用 → 落点

| 来源文件 | 吸收点 | 落点（纯函数/模块） |
|---|---|---|
| `anker_solix_storefront_extractor.py` | UA、`Accept-Encoding: gzip`、429 立即熔断 + 5xx 有界退避、sitemap 补全 URL、`.js` 可能返回 HTML 的探测陷阱 | `collectors/price/http.py`（请求/退避）、`probe.py`（HTML 判失败） |
| `batch_jackery_analyzer.py` | `products.json?limit=250` 分页、URL 归一、`collections/all/products.json` 回退、变体 `price/compare_at_price/available` 解析 | `collectors/price/http.py`、`normalize.py`、`stream.py` |
| `jackery_shopify_scraper.py` | 市场→币种表、Storefront/GraphQL 失败回退 products.json（一期只用 REST 回退路径） | `collectors/price/normalize.py`（currency 推断辅助） |

## 明确舍弃

| 项 | 原因 |
|---|---|
| `jackery_final_cart_prices.py` 及 cart/add 加购价 | 本期只采公开价，不引入加购链路 |
| Excel / CSV 导出、多 sheet by_sites | 产品落库 SQLite + raw `.json.gz`，不导出表 |
| `.bat` / CLI 调度流水线 | 由 `app/worker` + `app/scheduler` + jobs 表替代 |
| GraphQL Storefront 主路径 | 一期只用公开 `products.json` / `products/<handle>.js` |
| 单页 HTML offers / JSON-LD 主提取 | 与官方字段契约不一致；仅作探测失败旁证 |
| 任何 legacy 路径的 `import` | 禁止；逻辑手抄为纯函数后改名落仓 |

## 契约对齐备忘

- 价格：`.js` 整数原样入库；`.json` 十进制 ×100 取整；一律带 `currency`
- 字段：`handle/title/vendor/product_type/tags/featured_image/sku/price/compare_at_price/available`
- raw：每页一个 `.json.gz`；库表只存路径

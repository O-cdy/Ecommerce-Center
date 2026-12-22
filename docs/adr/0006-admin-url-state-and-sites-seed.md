# 0006. 后台地址状态与站点清单导入导出

## 状态

已采纳（2026-12-19）。

## 背景

看板 `url-state.js` 绑死看板字段。独立后台 `replaceState` 只写 `project_id`，壳 `writeView` 不写 `tab`。刷新后丢失「采集任务」和站点搜索。运行清单在库里，仓库脚本仍是历史 49 站。

## 决策

1. 抽出 `web/shared/query-state.js` 作为通用 query 原语。看板白名单仍由 `url-state.js` 维护。
2. 后台白名单：`project_id, tab, site_q, site_filter, site_brand`。`tab` 枚举 `projects|sites|fx|jobs`。壳内回到看板时删除 `tab/site_*`。
3. 站点清单用 `shop-intel.sites.v1` JSON 导出/导入。已存在 URL 可更新品牌/区域/币种/形态，但忽略导入文件中的 `enabled`。新 URL 默认停用。
4. `docs/seeds/ess-sites.seed.json` 只用于冷启动，不是运行真源。

## 后果

- 双入口刷新可保留后台 tab 与站点筛选。
- 接替开发以库和导出文件为准，不再把 60 站写回 49 站脚本。

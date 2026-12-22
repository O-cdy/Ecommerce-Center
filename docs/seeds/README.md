# 站点清单 seed

`ess-sites.seed.json` 是冷启动用的声明式清单，内容来自正式库只读导出。

运行真源是 SQLite `sites` 表。不要再维护平行的 Python URL 列表。`scripts/onboard_ess_sites.py` 是历史 49 站脚本，不是现网清单。

导入已存在 URL 时忽略文件里的 `enabled`，不会把已停用站静默启用。新 URL 默认停用，需探测。

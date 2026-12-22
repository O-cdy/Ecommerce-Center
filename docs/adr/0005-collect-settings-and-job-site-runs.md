# 0005. 采集配置表与站点级任务明细

## 状态

已采纳（2026-12-19）。

## 背景

每日采集时刻曾写在 `app/scheduler.py` 常量里，工作区又单独改过 09:00，形成双源。429 立即失败且不读 `Retry-After`。`jobs` 只有任务级原因拼接，0 产出仍可能标成功。站点清单的运行真源在 SQLite，历史脚本 `onboard_ess_sites.py` 仍是 49 站硬编码。

## 决策

1. 运行期只读 `collect_settings` 单行表：每日时/分、档位 `conservative|balanced|smoke`、`catch_up=once_if_missed|skip`。代码常量只作表空时的初始化默认（09:00，Asia/Shanghai）。
2. 限速与 429 处理任何档位都开启，后台不能关。429 不在 worker 里按 `Retry-After` 堵住后续站点；先记 `deferred` 再跑其他站，主列表结束后再补采。
3. 新增 `job_site_runs`，每站开始/结束落一行。任务成功口径：全部目标站 `ok` 且至少一站有变体；部分失败为 `partial`；全部失败或目标站数为 0 为 `失败`。`products_seen` / `variants_seen` 必须写整数。
4. 失败采集不得把昨日价写入今日 `variant_daily`。
5. 库是站点清单运行真源。`scripts/onboard_ess_sites.py` 是历史 49 站脚本，禁止把现网 60 站写回该硬编码列表。

## 后果

- 改采集时刻或档位走 `PATCH /api/collect-settings`，下一任务生效，不必为档位重启进程。
- 旧库启动 `init_db` 只 `CREATE IF NOT EXISTS`，不删业务数据。
- 开机自启仍是人工脚本，服务只检测约定文件名。
- 站点「今日」优先读当日 `job_site_runs`；没有当日明细但当日 `variant_daily` 有行时，状态是 `inventory`，不得显示成成功。更早业务日的落库只用于「最近成功采集」，并标明非逐站成功。

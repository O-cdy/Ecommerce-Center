# Windows 开机自启（runtime 端口，缺省 8768）

服务本身**只检测、不安装**自启。`GET /api/health` 的 `autostart.detected` 在当前用户 Startup 目录存在约定文件名 `ecommerce-center-8768.cmd`（或同名 `.lnk`）时为 true。正式端口读 `.oharness/runtime.json` 的 `products.shop-intel.port`，缺省 `8768`。

## 安装

仓库脚本默认不执行：

```powershell
cd products/shop-intel
powershell -File scripts/install_windows_autostart.ps1
```

写入位置：

`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\ecommerce-center-8768.cmd`

## 库路径

- 验收与日常重启继续用拷贝库，并在非真采集窗口设置 `SHOP_INTEL_DISABLE_WORKER=1`。
- 默认正式库路径是产品目录下的 `data/shop_intel.sqlite3`。覆盖变量是 `SHOP_INTEL_DB_PATH`。
- `GET /api/health` 用 `db_path`、`db_is_production`、`worker_disabled`、`scheduler.registered`、`scheduler.next_run` 标明当前库和调度。拷贝库且 worker 关闭时，后台应显示「非正式库 / 调度关闭」。
- 脚本不传 `-DbPath` 时，cmd 只留下注释，**不会**自动指向 `data/shop_intel.sqlite3`。
- 生产若要指向正式库、关闭 `SHOP_INTEL_DISABLE_WORKER`、注册调度或安装开机自启，必须另开变更，人工确认后再写入。推荐不等于授权。

示例（拷贝库，需自行改路径）：

```powershell
powershell -File scripts/install_windows_autostart.ps1 -DbPath "D:\path\to\accept-dbs\shop.runtime-copy.sqlite3" -DisableWorker
```

## 回滚

删除 Startup 目录中的 `ecommerce-center-8768.cmd` / `.lnk` 即可。本轮不改本机已有 Startup 项。

## 未启用

截至本文写入时，本机 Startup 仍只有 news-board / Ollama 一类项。未运行安装脚本前，自启标「未启用」。

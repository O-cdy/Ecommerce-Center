# shop-intel

竞品 Shopify 价格情报。技术标识 `shop-intel` 与侧栏上的展示名分开。展示名只改 `manifest.json`。

## 文档

- 范围：[PRD.md](PRD.md)
- 结构与选型：[docs/architecture.md](docs/architecture.md)
- 决策：[docs/adr/0001-python-sqlite-service-baseline.md](docs/adr/0001-python-sqlite-service-baseline.md)、[docs/adr/0002-bypass-mount.md](docs/adr/0002-bypass-mount.md)
- 底座接入步骤见底座 `docs/playbooks/add-product.md`。这里不抄。

## 命令

在本目录：

```text
python -B sync_display_name.py
python -B check.py
```

改展示名只改 `manifest.json` 的 `display_name`，再运行第一条。`id` 保持 `shop-intel`。

打开静态入口：直接打开 `index.html`，或从底座壳进入。这一页离线可读。

启动服务：未启用。不要把「没有进程」当成 API 或数据库已接通。接通后服务听 `127.0.0.1:8767`，与打开静态入口是两件事。

## 依赖

脚手架只用 Python 3.11 标准库。FastAPI 与 Uvicorn 在实现服务时再写入依赖声明，现在未启用。

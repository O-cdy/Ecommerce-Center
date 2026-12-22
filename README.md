# shop-intel

竞品 Shopify 公开价采集与看板（OHarness service 产品）。

## 启动

```bash
cd products/shop-intel
python -m pip install -r requirements.txt
python -m app.main
```

浏览器打开：<http://127.0.0.1:8768/>（壳） / <http://127.0.0.1:8768/web/admin/> / <http://127.0.0.1:8768/web/board/>

默认绑定读 `.oharness/runtime.json` 的 `products.shop-intel.port`，缺省 `127.0.0.1:8768`。数据在 `data/`（已 gitignore）。

## 测试

```bash
python -m pytest tests/ -v
python scripts/smoke_collect.py --project smoke-ess
```

## 布局

冻结示意图：`docs/layout/phase1-wireframes.html`（实现对照，勿再磨图）。

## 计划

`docs/plans/2026-12-17-vertical-slice-collect-store.md`

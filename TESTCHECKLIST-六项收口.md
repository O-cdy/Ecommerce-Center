# 测试清单 · 六项产品级收口

UTC: 2026-12-18T06:55:00Z · 基线 `1dfb2ef`

| 项 | 命令 / 断言 | 结果 |
|---|---|---|
| 单测 | `pytest -q` | 64 passed |
| 方案 C | `tests/test_scheme_c_kpi_new.py` | OK |
| formatDeltaPct | `tests/test_format_delta_pct.py` | OK |
| 看板冷路径 2d | `python scripts/bench_board_query.py` | BENCH_OK p95≈160 |
| 看板冷路径 30d | `python scripts/bench_board_query.py --days 30` | BENCH_OK p95≈156 |
| HTTP 12 路径 | `python scripts/http_skus_bench.py --rounds 9` | HTTP_BENCH_OK p95_max≈160 |
| 采集冒烟 | `python scripts/smoke_collect.py` | SMOKE_OK |
| 浏览器验收 | `python scripts/accept_browser.py` ×2 | ACCEPT_BROWSER_OK |
| 正式库指纹 | SHA256 `df014c025470e1ea25dc335e14d7532a9026c6c704846bdd98bb17ea5c7d0aad` / 45985792 | MATCH |

目视（本机 :8767 重启后）：1440 表、1280 价列、390 卡+Insight、抽屉、Admin 汇率/任务。

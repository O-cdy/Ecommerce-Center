"""formatDeltaPct contract against web/shared/format.js via Node ESM."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FMT = ROOT / "web" / "shared" / "format.js"


def _node_eval(expr: str) -> str:
    uri = FMT.resolve().as_uri()
    script = (
        f"import {{ formatDeltaPct }} from {json.dumps(uri)};\n"
        f"const out = {expr};\n"
        f"process.stdout.write(out == null ? 'NULL' : Buffer.from(String(out), 'utf8').toString('hex'));\n"
    )
    r = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(ROOT),
        check=False,
    )
    if r.returncode != 0:
        raise AssertionError(r.stderr or r.stdout or f"node exit {r.returncode}")
    return bytes.fromhex(r.stdout).decode("utf-8")


def test_format_delta_pct_cases():
    dash = "\u2014"
    assert _node_eval("formatDeltaPct(1100, 1000)") == "+10.0%"
    assert _node_eval("formatDeltaPct(900, 1000)") == "-10.0%"
    assert _node_eval("formatDeltaPct(1000, 1000)") == "0%"
    assert _node_eval("formatDeltaPct(null, 1000)") == dash
    assert _node_eval("formatDeltaPct(1000, null)") == dash
    assert _node_eval("formatDeltaPct(1000, 0)") == dash

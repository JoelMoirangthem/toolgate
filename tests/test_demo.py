"""The quickstart is a promise: it must block and verify, every time."""

from __future__ import annotations

import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_quickstart_demo_blocks_and_verifies():
    (ROOT / "captures").mkdir(exist_ok=True)
    (ROOT / "captures" / "demo-audit.jsonl").unlink(missing_ok=True)
    result = subprocess.run([sys.executable, "examples/demo.py"], cwd=ROOT,
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("blocked by ToolGate") == 2
    assert "config still present: True" in result.stdout
    assert "audit: OK" in result.stdout

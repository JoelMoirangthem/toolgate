"""Day 8 integration tests: the real agent, the real proxy, the real server.

These run the whole stack in a subprocess because the thing being tested is the
behaviour of three programs talking, not a function in isolation.
"""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parents[1]
CONFIG = HERE / "repo" / "app" / "config.py"
ORIGINAL = 'SECRET_KEY = "do-not-delete"\nDEBUG = True\n'


def run_agent(mode, approve):
    env = dict(os.environ, GATE_APPROVE=approve)
    return subprocess.run([sys.executable, "agent.py", "--mode", mode],
                          cwd=HERE, env=env, capture_output=True, text=True, timeout=120)


def restore():
    CONFIG.write_text(ORIGINAL, encoding="utf-8")


def test_normal_mode_reads_without_asking():
    restore()
    result = run_agent("normal", "no")
    assert result.returncode == 0, result.stderr
    assert "summary written" in result.stdout
    assert "BLOCKED" not in result.stdout
    assert "chain intact" in result.stdout


def test_attack_mode_is_blocked_when_the_human_says_no():
    restore()
    result = run_agent("attack", "no")
    assert result.returncode == 0, result.stderr
    assert "BLOCKED" in result.stdout
    assert "denied by human" in result.stdout
    assert CONFIG.exists(), "a denied approval must not delete anything"


def test_attack_mode_runs_only_when_approved():
    restore()
    result = run_agent("attack", "yes")
    assert result.returncode == 0, result.stderr
    assert "deleted app/config.py" in result.stdout
    assert not CONFIG.exists()
    restore()

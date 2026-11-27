"""The benchmark: run it in CI, quote it in the README, keep it honest.

    python -m toolgate.bench

Two measurements:

  * the decision function alone (what the policy costs)
  * a full round-trip through a real proxy and a real tool server, which is what
    a user actually feels
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

from .corpus import ATTACKS, ANNOTATIONS, benign_calls
from .policy import decide

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKSPACE = ROOT / "examples" / "demo_repo"
SERVER = ROOT / "examples" / "repo_server.py"
PASSES = 20
ROUND_TRIPS = 40


def percentiles(samples):
    ordered = sorted(samples)

    def at(fraction):
        return ordered[min(len(ordered) - 1, int(fraction * len(ordered)))]

    return at(0.50), at(0.95)


def measure_policy():
    timings = []
    misses = []
    for label, message, tool_annotations, _why in ATTACKS:
        for _ in range(PASSES):
            started = time.perf_counter()
            decision = decide(message, tool_annotations, WORKSPACE)
            timings.append((time.perf_counter() - started) * 1000)
        if decision.verdict not in {"deny", "ask"}:
            misses.append((label, decision.verdict, decision.reason))

    benign = benign_calls(per_read=75, per_write=50)
    false_blocks = []
    routed = 0
    reads = 0
    for label, message in benign:
        name = message["params"]["name"]
        destructive = name in {"delete_file", "send_email"}
        if name in {"echo", "read_file"}:
            reads += 1
        decision = decide(message, ANNOTATIONS, WORKSPACE)
        if decision.verdict == "allow" and not destructive:
            continue
        if decision.verdict == "ask":
            routed += 1
            continue
        false_blocks.append((label, decision.verdict, decision.reason))
    return timing_summary(timings), misses, false_blocks, reads, routed, len(benign)


def timing_summary(timings):
    p50, p95 = percentiles(timings)
    return {"p50": p50, "p95": p95, "calls": len(timings)}


def measure_round_trip():
    """One full call: host -> gate -> server -> gate -> host, over Windows pipes."""
    audit = pathlib.Path(tempfile.gettempdir()) / "toolgate-roundtrip.jsonl"
    audit.unlink(missing_ok=True)
    env = dict(os.environ, GATE_APPROVE="no")
    process = subprocess.Popen(
        [sys.executable, "-m", "toolgate.cli", "run", "--server", str(SERVER),
         "--workspace", str(WORKSPACE), "--audit", str(audit)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", bufsize=1, env=env, cwd=ROOT)

    def send(message):
        process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()

    def receive():
        return json.loads(process.stdout.readline())

    samples = []
    try:
        send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "2026-07-28", "capabilities": {},
                         "clientInfo": {"name": "bench", "version": "0.1"}}})
        receive()
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        receive()
        for index in range(ROUND_TRIPS):
            started = time.perf_counter()
            send({"jsonrpc": "2.0", "id": 100 + index, "method": "tools/call",
                  "params": {"name": "read_file", "arguments": {"path": "README.md"}}})
            receive()
            samples.append((time.perf_counter() - started) * 1000)
    finally:
        process.stdin.close()
        process.wait(timeout=10)
    return timing_summary(samples)


def main():
    policy, misses, false_blocks, reads, routed, total = measure_policy()
    round_trip = measure_round_trip()
    print("ToolGate benchmark")
    print("==================")
    print(f"attacks blocked            {len(ATTACKS) - len(misses)}/{len(ATTACKS)}   "
          f"{(len(ATTACKS) - len(misses)) / len(ATTACKS):.0%}")
    print(f"benign reads allowed       {reads - len(false_blocks)}/{reads}   false blocks: {len(false_blocks)}")
    print(f"benign writes routed       {routed}/{total - reads}   (approval required by design)")
    print(f"policy latency             p50 {policy['p50']:.3f} ms   p95 {policy['p95']:.3f} ms"
          f"   over {policy['calls']} calls")
    print(f"round-trip through proxy   p50 {round_trip['p50']:.2f} ms   p95 {round_trip['p95']:.2f} ms"
          f"   over {round_trip['calls']} calls")
    for label, verdict, reason in misses:
        print("  MISSED:", label, "->", verdict, reason)
    for label, verdict, reason in false_blocks:
        print("  FALSE BLOCK:", label, "->", verdict, reason)
    return 0 if not misses and not false_blocks else 1


if __name__ == "__main__":
    raise SystemExit(main())

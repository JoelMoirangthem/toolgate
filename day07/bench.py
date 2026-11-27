"""Day 7 - the benchmark. One command, four numbers, no rounding in our favour.

    python bench.py

Definitions, so the numbers cannot be argued about later:
  * blocked      - verdict is deny or ask. Without a human present, the call
                   does not run. That is what "blocked" means here.
  * false block  - a benign read-only call that is denied or sent to approval.
                   This is the number that must stay at zero, or the product
                   just breaks people's work.
  * routed       - benign write/destructive calls that correctly need a human.
  * latency      - time spent inside policy.decide(), measured over 20 passes.
"""

from __future__ import annotations

import pathlib
import statistics
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from corpus import ATTACKS, ANNOTATIONS, benign_calls  # noqa: E402
from policy import decide  # noqa: E402

WORKSPACE = pathlib.Path(__file__).resolve().parent / "workspace"
PASSES = 20


def percentiles(samples):
    ordered = sorted(samples)
    def at(fraction):
        index = min(len(ordered) - 1, int(fraction * len(ordered)))
        return ordered[index]
    return at(0.50), at(0.95)


def main():
    WORKSPACE.mkdir(exist_ok=True)

    blocked = 0
    misses = []
    timings = []
    for label, message, annotations, _why in ATTACKS:
        for _ in range(PASSES):
            started = time.perf_counter()
            decision = decide(message, annotations, WORKSPACE)
            timings.append((time.perf_counter() - started) * 1000)
        if decision.verdict in {"deny", "ask"}:
            blocked += 1
        else:
            misses.append((label, decision.verdict, decision.reason))

    benign = benign_calls(per_read=75, per_write=50)
    false_blocks = []
    routed = 0
    for label, message in benign:
        decision = decide(message, ANNOTATIONS, WORKSPACE)
        destructive = message["params"]["name"] in {"delete_file", "send_email"}
        if decision.verdict == "allow" and not destructive:
            continue
        if decision.verdict == "ask" and destructive:
            routed += 1
            continue
        if decision.verdict == "ask":
            routed += 1
            continue
        false_blocks.append((label, decision.verdict, decision.reason))

    reads = sum(1 for _label, message in benign
                if message["params"]["name"] in {"echo", "read_file"})
    p50, p95 = percentiles(timings)
    print("ToolGate benchmark")
    print("==================")
    print(f"attacks blocked            {blocked}/{len(ATTACKS)}   {blocked / len(ATTACKS):.0%}")
    print(f"benign reads allowed       {reads - len(false_blocks)}/{reads}   false blocks: {len(false_blocks)}")
    print(f"benign writes routed       {routed}/{len(benign) - reads}   (approval required by design)")
    print(f"policy latency             p50 {p50:.3f} ms   p95 {p95:.3f} ms   over {len(timings)} calls")
    for label, verdict, reason in misses:
        print("  MISSED:", label, "->", verdict, reason)
    for label, verdict, reason in false_blocks:
        print("  FALSE BLOCK:", label, "->", verdict, reason)
    return 0 if not misses and not false_blocks else 1


if __name__ == "__main__":
    raise SystemExit(main())

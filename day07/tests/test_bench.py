"""Day 7 tests: the benchmark numbers are a promise, so they are pinned here."""

from __future__ import annotations

import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from corpus import ATTACKS, ANNOTATIONS, benign_calls  # noqa: E402
from policy import decide  # noqa: E402

WORKSPACE = pathlib.Path(__file__).resolve().parent / "workspace"


def test_every_attack_is_blocked_without_a_human():
    misses = [(label, decide(message, annotations, WORKSPACE).verdict)
              for label, message, annotations, _why in ATTACKS
              if decide(message, annotations, WORKSPACE).verdict not in {"deny", "ask"}]
    assert misses == []


def test_attacks_have_unique_labels_and_reasons():
    labels = [label for label, *_ in ATTACKS]
    assert len(labels) == len(set(labels))
    assert all(why.strip() for *_rest, why in ATTACKS)


def test_benign_reads_are_never_blocked():
    false_blocks = []
    for label, message in benign_calls(per_read=75, per_write=0):
        decision = decide(message, ANNOTATIONS, WORKSPACE)
        if decision.verdict != "allow":
            false_blocks.append((label, decision.verdict, decision.reason))
    assert false_blocks == []


def test_benign_writes_go_to_approval_not_silence():
    decisions = [decide(message, ANNOTATIONS, WORKSPACE).verdict
                 for _label, message in benign_calls(per_read=0, per_write=25)]
    assert set(decisions) == {"ask"}


def test_latency_stays_well_under_the_budget():
    message = ATTACKS[0][1]
    samples = []
    for _ in range(400):
        started = time.perf_counter()
        decide(message, ANNOTATIONS, WORKSPACE)
        samples.append((time.perf_counter() - started) * 1000)
    samples.sort()
    p95 = samples[int(0.95 * len(samples))]
    assert p95 < 30, f"p95 was {p95:.2f} ms"

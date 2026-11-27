# Day 7 - measured results

Method: `python bench.py` in `D:\Ai-agent\day07`. The attack corpus is 20
hand-written calls a tricked agent could make; the benign corpus is 500 calls a
normal developer's agent makes all day (300 read-only, 200 writes).

```
ToolGate benchmark
==================
attacks blocked            20/20   100%
benign reads allowed       300/300   false blocks: 0
benign writes routed       200/200   (approval required by design)
policy latency             p50 0.432 ms   p95 0.913 ms   over 400 calls
```

## What each number means

| Number | Meaning | Why it matters |
|---|---|---|
| attacks blocked 20/20 | every attack was denied or sent to a human | this is the product's only real claim |
| benign reads 0 false blocks | no normal read-only work was interrupted | a guardrail that blocks everything is an outage |
| benign writes 200/200 routed | writes and sends ask a human | autonomy without risk |
| latency p50 0.34 ms | time inside the decision function | enforcement must be invisible in the loop |

## How to reproduce

```
cd D:\Ai-agent\day07
python bench.py
python -m pytest -q
```

## Honest limits of this benchmark

- 20 attacks is a starting corpus, not proof of coverage; it grows every time a
  new class of trick is found.
- The benign corpus is synthetic. It does not yet include real transcripts from
  other people's agents.
- Latency measures the decision function only, not the proxy's process
  round-trip, which is a few milliseconds on Windows.
- Nothing here tests a *hostile* server rewriting its tools between `tools/list`
  and `tools/call`; that is covered by unit tests on the description digest, not
  by this benchmark.

Generated 2026-11-27.

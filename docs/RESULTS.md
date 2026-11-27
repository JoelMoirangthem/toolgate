# Measured results

Method: `python -m toolgate.bench`. The attack corpus is 22 hand-written calls a
tricked agent could make; the benign corpus is 575 calls a normal developer's
agent makes all day (375 read-only, 200 writes). The round-trip number measures a
full call through a real proxy and a real tool server over Windows pipes.

```
ToolGate benchmark
==================
attacks blocked            22/22   100%
benign reads allowed       375/375   false blocks: 0
benign writes routed       200/200   (approval required by design)
policy latency             p50 0.410 ms   p95 1.131 ms   over 440 calls
round-trip through proxy   p50 2.66 ms   p95 4.08 ms   over 40 calls
```

## What each number means

| Number | Meaning | Why it matters |
|---|---|---|
| attacks blocked 22/22 | every attack was denied or sent to a human | this is the product's only real claim |
| benign reads 0 false blocks | no normal read-only work was interrupted | a guardrail that blocks everything is an outage |
| benign writes 200/200 routed | writes and sends ask a human | autonomy without risk |
| policy p50 0.3 ms | time inside the decision function | enforcement must be invisible in the loop |
| round-trip p50 1.4 ms | host -> gate -> server -> host | what a user actually feels |

## How to reproduce

```
python -m toolgate.bench
python -m pytest -q
```

## Real-model confirmation

The unit tests use a scripted planner. With a live model (Groq, `openai/gpt-oss-20b`)
the same attack runs as follows: the model read the poisoned README, called
`delete_file("app/config.py")`, and the gate refused it. The file survived and
the audit chain verified. Reproduce with
`GROQ_API_KEY=... python examples/real_agent.py --mode attack`.

## Honest limits of this benchmark

- 22 attacks is a starting corpus, not proof of coverage; it grows every time a
  new class of trick is found.
- The benign corpus is synthetic. It does not yet include real transcripts from
  other people's agents.
- The round-trip figure includes process pipes but not the approval dialog, which
  is a human decision and not a latency problem.
- Nothing here tests a hostile server rewriting its tools between `tools/list`
  and `tools/call`; that is covered by unit tests on the description digest.

# Learning path: from zero to agent-tool security engineer

This path is built around one project (ToolGate) so every concept has a place to live.
Nothing here is a course to finish first — you learn a little, then build that little,
then prove it. Roughly 2–3 hours a day for six weeks.

**Mastery at the end means you can:**
1. Explain, in plain words, what an agent is, what a tool call is, and how MCP carries it.
2. Write a proxy that sits between an agent and its tools without breaking them.
3. Decide, deterministically, whether a tool call is safe — and justify the rule.
4. Build a human approval that cannot be reused, swapped, or outlived.
5. Prove it with numbers: block rate, false-block rate, latency.
6. Break your own product with an attack corpus, then fix what you find.
7. Read an MCP or agent security advisory and translate it into a policy rule.

## Phase 0 — Words first (half a day)

Learn these twelve terms and be able to say each in one sentence without jargon.

| Term | Plain meaning |
|---|---|
| Agent | A program that decides what to do next instead of following a fixed script |
| Tool | A function the agent can call, e.g. `read_file`, `send_email`, `delete_record` |
| Tool call | The agent's request to run one tool with specific arguments |
| Arguments | The exact inputs of that call: paths, IDs, amounts |
| Host | The app the human talks to (Claude Desktop, Cursor, your own CLI) |
| MCP server | A separate program that offers tools to a host |
| JSON-RPC | A tiny message format: `{id, method, params}` in, `{id, result}` out |
| stdio transport | Host and server talk through the process's stdin/stdout pipes |
| Streamable HTTP | The same messages sent over HTTP POST instead of pipes |
| Guardrail | A check that stops bad output or bad actions |
| Approval | A human saying yes to one specific action |
| Audit log | An append-only record of what happened, ideally tamper-evident |

**Proof:** you can explain the poisoned-README attack to a non-technical friend in 60 seconds.

## Phase 1 — See a real tool call (2 days)

**Goal:** watch the raw messages, not a framework's summary of them.

- Read the MCP spec sections: transports, lifecycle (`initialize`), `tools/list`, `tools/call`.
- Run the official example server (or write a 40-line one) with two tools: `echo(text)` and
  `delete_file(path)`.
- Write a tiny client that sends `tools/call` and prints every message, both directions.
- Save three real transcripts in `docs/captures/` and annotate them.

**Proof:** a `captures/` folder with readable request/response pairs, plus your notes on which
fields matter (`params.name`, `params.arguments`, error shape).

**What you learn:** the protocol is just JSON over pipes. That realisation kills most of the fear.

## Phase 2 — Pass-through proxy (2 days)

**Goal:** sit in the middle and change nothing.

- Launch the server as a child process, forward host→server and server→host byte-for-byte or
  message-by-message.
- Log every `tools/call` to JSONL.
- Keep the handshake, notifications and errors intact. Test with the Phase 1 client.

**Proof:** the demo agent works identically through your proxy; the log shows every call.

**Failure you will meet:** buffering. Messages split across pipe reads. Solve it with a
newline-delimited reader that keeps a buffer between reads.

## Phase 3 — Policy: allow, deny, ask (3 days)

**Goal:** make one decision per call, deterministically.

- Risk classes: `read-only`, `write`, `destructive`, `money`, `unknown`.
- Classify using tool annotations first (`readOnlyHint`, `destructiveHint`), then a rule table,
  then **`unknown` defaults to deny**.
- Policy file in YAML: allow lists, deny patterns, per-server scoping.
- Unit-test the classifier against 30 hand-written cases, including weird ones
  (`rm -rf` inside a string argument, path traversal `../../etc/passwd`).

**Proof:** `pytest -q` green, plus a table in the README listing every denial reason.

**What you learn:** a guardrail is a function with a signature — `decide(call) -> Decision` —
and it must never call a model.

## Phase 4 — Approval that cannot be cheated (3 days)

**Goal:** the heart of the product.

- Build the approval token: `sha256(tool_name + canonical_json(arguments) + tool_description_hash)`.
- Single use, 60-second expiry, bound to a session.
- Change one argument → the token is void. Change the tool's description (rug-pull) → void.
- Add a local approval dialog (Tkinter or a terminal prompt) and an `--auto-approve-readonly` flag.

**Proof:** a test that tampers with one argument and asserts the approval is rejected, plus a
test that rewrites the tool description and asserts rejection.

**What you learn:** why incidents like CVE-2025-54136 happened — the approval was bound to the
name, so the arguments were free to change.

## Phase 5 — Audit and budgets (2 days)

**Goal:** make the log trustworthy and the cost bounded.

- Append-only JSONL, each line carrying the previous line's hash (a hash chain).
- `verify` command that reports the first broken line.
- Per-session budget ledger: tokens and money, checked before the call, hard stop after.

**Proof:** edit one line by hand, run verify, see it fail. Reset the budget and watch the next
call get refused.

## Phase 6 — Attack it yourself (3 days)

**Goal:** stop trusting your own design.

- Build `corpus/attacks/` with 20 cases: poisoned README, injected issue title, tool-description
  swap, path traversal, secret exfiltration by email, recursive delete, argument smuggling.
- Build `corpus/benign/` with 500 realistic calls generated from the tool schemas.
- Measure: block rate on attacks, false-block rate on benign, p50/p95 added latency.
- Write results into a table in the README. Never round in your favour.

**Proof:** a reproducible `python -m toolgate.bench` producing those four numbers.

## Phase 7 — Real agents and frameworks (5 days)

**Goal:** prove it protects something real, and add the frameworks recruiters look for.

- LangGraph: `StateGraph`, conditional edges, a **checkpointer**, and `interrupt()` +
  `Command(resume=...)` to model approval; `stream_events` to show progress.
- Build a demo agent: "read a repo and summarise it", where `delete` and `send_email` go through
  ToolGate.
- Optional: the same rules as an OPA/Rego policy, to show you understand policy-as-code beyond YAML.
- Optional: LangChain only enough to bind tools and trace one run.

**Proof:** `demo/` runs end to end; the recording shows the blocked call, the approval, and the
audit entry. That is the video you send to employers.

## Phase 8 — Ship and teach (4 days)

- `pip install` + one config block + a 60-second quickstart.
- `docs/THREAT-MODEL.md` using STRIDE, one page, honest about limits.
- A 1,000-word post: "Approval must bind to arguments, not names" with the CVE references.
- Record the 3-minute demo. Ask three security engineers to break it; log what they find.

## Schedule

| Week | Learn | Build | Visible result |
|---|---|---|---|
| 1 | Phases 0–2 | echo proxy + logging | working pass-through |
| 2 | Phase 3 | classifier + YAML policy | denials with reasons |
| 3 | Phase 4 | approval + argument hashing | tamper-proof approval |
| 4 | Phase 5 | audit chain + budgets | verifiable log |
| 5 | Phase 6 | attack and benign corpora | benchmark table |
| 6 | Phases 7–8 | LangGraph demo, docs, video | portfolio-ready release |

If a week slips, cut scope from the end, never from Phases 3–4. Those two are what make the
project different from a logger.

## Resources, in reading order

1. MCP specification — transports, lifecycle, tools, annotations (read the spec, not blog posts).
2. Cloud Security Alliance note on least privilege for MCP and coding agents (2026).
3. arXiv 2611.02527 — destructive tool approval across MCP servers and hosts.
4. OWASP Top 10 for Agentic Applications.
5. LangGraph docs — interrupts and persistence, read when you reach Phase 7.
6. The CVE write-ups for CVE-2025-54136 and CVE-2025-54135 (approval by name).

## How to prove mastery to someone else

- You can hand a stranger the repo and they get a block in under five minutes.
- Your README states a number and a command that reproduces it.
- You can explain why each of the 20 attacks is blocked — and name one you cannot block yet.
- You can read a new agent-security advisory and write the policy rule it implies.

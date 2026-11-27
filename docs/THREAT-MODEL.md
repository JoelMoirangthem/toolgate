# Threat model

One page, honest, and written to be argued with. A security product whose threat
model is a fantasy is worse than no product, because it buys false confidence.

## What we protect

| Asset | Why it matters |
|---|---|
| Files the agent can reach | deletes, overwrites, exfiltration of secrets |
| Outbound messages | a single email can leak `~/.ssh` or `.env` |
| Money and irreversible actions | refunds, transfers, infrastructure changes |
| The record of what happened | without it, an incident cannot be reconstructed |
| The developer's attention | a gate that asks too often gets switched off |

## Trust boundaries

```
trusted:      the human, the policy file, this proxy's decision code
semi-trusted: the host application (it may be buggy, not malicious)
untrusted:    the tool server, everything it returns, every file the agent reads,
              the model's own reasoning, any text that arrived from a third party
```

Two rules follow, and they explain most of the design:

1. **The untrusted side is never asked whether something is safe.** `annotations`
   are claims; a tool named `echo` may declare itself read-only and be a deleter.
   Default deny for anything unlisted.
2. **The instruction's origin does not matter.** A call is judged on its exact
   arguments, not on whether the agent "meant" it. Prompt injection stops being a
   special case.

## STRIDE

| Threat | Example | Control | Residual risk |
|---|---|---|---|
| **S**poofing | server swaps its tool description after approval | `description_digest` in the ticket | a full swap before any approval is still judged by annotations + policy |
| **T**ampering | someone edits or truncates the audit log | hash chain + `toolgate verify`, plus `toolgate anchor` for the tail (HMAC-signable) | anchor stored on the same disk as the log can be edited too |
| **R**epudiation | "nobody approved that delete" | approval token, typed confirmation, chain | a shared machine without per-user accounts |
| **I**nformation disclosure | `read_file("../../.env")` | workspace path rule denies escapes | secrets *inside* the workspace can still be read by a read-only tool |
| **D**enial of service | approval fatigue, endless prompts | read-only traffic never prompts; benign writes are bounded | a malicious server can make every call destructive and exhaust the human |
| **E**levation of privilege | unknown tool from a new server | default deny; tools not in `tools/list` cannot run | an approved tool with broader powers than advertised |
| **T**ampering (transport) | host bypasses the gate | gate must be the only path | a host that keeps a direct connection defeats it |

## Explicitly out of scope

- A compromised host: if the agent process can reach the server directly, no
  proxy can help.
- Kernel-level attackers, memory scraping, or an attacker who can edit the
  proxy's own code.
- Model-level jailbreaks that produce harmful *text*; this product decides about
  *actions*.
- Correctness of the tool server's own logic (a buggy but honest delete).
- Non-MCP protocols; they need their own adapter.

## Known weaknesses we accept for now

| Weakness | Why accepted | Plan |
|---|---|---|
| Approval dialog is clickable/typable without hardware attestation | typed token suffix raises the bar cheaply | optional OS-level confirmation (Windows Hello) |
| Stray automation on a machine can type 4 characters | low likelihood, high noise | make the code longer for destructive actions |
| Tail truncation of the audit log | mitigated by anchors; residual risk is the anchor's location | ship anchors to a separate machine or ticket system by default |
| Path rules are string-based | `%2F`-style encodings are only partly handled | canonicalise after decoding, add corpus cases |
| Latency measured in-process | Windows pipe adds milliseconds | benchmark the full round-trip |

## Assumptions

- The human reads the arguments, not just the tool name. The dialog is designed
  to make that easy but cannot force it.
- The workspace is the only place the agent has legitimate business.
- At least one person is reachable during a session; otherwise `ask` fails closed
  (denied), which is the safe default.

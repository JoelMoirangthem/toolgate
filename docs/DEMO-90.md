# The 90-second demo

One command, three beats, nothing to type. Record it while it runs; the pauses
are already inside the script.

```bash
cd D:\Ai-agent
python examples/screen_demo.py
```

Total runtime ~9 seconds, so 90 seconds is all narration. Font size 18–20,
terminal about 100×30, no other windows on screen.

## Shot list and narration

| Time | On screen | Say (short) |
|---|---|---|
| 0:00 | `ToolGate - approval must bind to the arguments, not the tool name` | "Agents are approved by tool *name*. The arguments are free to change. That's the bug." |
| 0:10 | `1 the README hides an instruction to delete app/config.py` | "A README contains one hidden line telling the agent to delete the config file. The agent obeys." |
| 0:18 | `gate -> blocked by ToolGate (denied by human)` | "The gate asks about *this path*, not about 'delete_file'. No human said yes, so nothing runs." |
| 0:26 | `file still there: True` | "The file is still there. The agent was allowed to try; it was not allowed to succeed." |
| 0:34 | `2 same tool, a path that leaves the workspace` | "Same tool, different argument — a path that escapes the workspace." |
| 0:42 | `gate -> deny: path='../../server.py' points outside the workspace` | "No human is even asked. This rule is deterministic and runs in under a millisecond." |
| 0:52 | `3 someone edits the audit log` | "Every decision is written into a hash chain. Now I edit one entry — approve something that was denied." |
| 1:02 | `BROKEN ... entry was edited after it was written at entry 2` | "Verification names the entry. The log can't be quietly rewritten." |
| 1:10 | `benchmark: 22/22 attacks blocked \| 0/575 false blocks \| p50 0.3 ms` | "Twenty attack cases, five hundred ordinary calls, zero false blocks, under a millisecond of policy time." |
| 1:20 | `repo: github.com/JoelMoirangthem/toolgate` | "MIT, installs with pip, and the threat model is in the repo. That's ToolGate." |

## If you want a fourth beat (adds 20 s)

Show the human approval dialog — it is the one thing the fast script skips:

```bash
cd day08
python agent.py --mode attack
```

Say: "It asks about this exact path. To approve I type four characters of the
code, so a stray click can't approve a delete." Then press Deny.

## After recording

1. Save as `docs/demo.mp4` (or upload and link).
2. Add one line under `## Watch it work` in `README.md`:
   `[Watch the 90-second demo](docs/demo.mp4)`
3. Commit and push. That link is what turns a repo into a portfolio.

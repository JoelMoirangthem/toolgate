# Five design-partner messages

Rules for all five: no pitch deck, no "revolutionary", one clear ask, and always
ask for **criticism** rather than adoption. Criticism improves the threat model
and gives you the next corpus cases; adoption comes later, if at all.

Repo: https://github.com/JoelMoirangthem/toolgate

---

## 1. Application security engineer at a company deploying agents

**Subject:** would this break in your setup? (MCP tool approval)

> Hi <name> — you've been through agent reviews, so this is the person I most want
> to be wrong in front of.
>
> I built a small MCP gate: a risky tool call is blocked until a human approves
> the exact arguments, and the decision goes into a hash-chained log. It blocks
> 20/20 attack cases with 0/500 false blocks on ordinary reads, at under a
> millisecond of policy time.
>
> Where would it break in your environment — approval fatigue, service accounts,
> a host that bypasses the proxy? Fifteen minutes of your scepticism would be
> worth more than a week of my own testing: https://github.com/JoelMoirangthem/toolgate

## 2. Platform / infrastructure lead running CI agents

**Subject:** agents in CI with write access — one question

> Hi <name> — your pipelines probably run agents that can already push, delete or
> open PRs. Mine can too, and I did not like how the approval worked: it approves
> a tool *name*, so the arguments are free to change later.
>
> I wrote a gate that binds approval to `sha256(name + arguments + tool
> description)`, single use, 60 seconds, with a verifiable log. Open source, MIT.
>
> Question: in a non-interactive CI runner, would fail-closed approval help you,
> or would it just block the job? I'd value your answer more than a star:
> https://github.com/JoelMoirangthem/toolgate

## 3. Engineer building an MCP host or agent framework

**Subject:** MCP approval, bound to arguments instead of names

> Hi <name> — I read your work on <host/framework>. I'm curious how you handle
> the case where a tool was approved once under a name, then its description or
> arguments change underneath the approval.
>
> I built a reference implementation that hashes the arguments and the tool
> description into the approval, rejects replays, and keeps a tamper-evident log.
> It's a proxy, so it works with any MCP server: https://github.com/JoelMoirangthem/toolgate
>
> If you see a flaw in the model, I'd rather hear it now than after shipping.

## 4. Maintainer of an MCP server in the public registry

**Subject:** one attack case for your server's tool descriptions

> Hi <name> — thanks for maintaining <server>. I'm collecting real attack cases
> for a small approval gate, and your tools are a good example of the risk if a
> client only remembers tool names.
>
> Concrete ask: does your server annotate destructive tools with
> `destructiveHint`, or do clients have to guess? If you'd rather not, no problem
> — I'll add a case based on what the schema claims and note it as unannotated.
>
> Context if useful: https://github.com/JoelMoirangthem/toolgate

## 5. Engineering manager hiring for agent infrastructure

**Subject:** built an MCP approval gate — happy to be told what's missing

> Hi <name> — I'm an AI agent engineer, and instead of another chatbot demo I
> built the enforcement layer: an MCP proxy that blocks destructive tool calls
> until a human approves the exact arguments, with a typed confirmation and a
> hash-chained audit log.
>
> Measured: 20/20 attacks blocked, 0/500 false blocks, p50 0.4 ms policy time,
> 36 tests, threat model included. MIT: https://github.com/JoelMoirangthem/toolgate
>
> If you have ten minutes, I'd like to know which part you'd expect to fail in
> production. That feedback is more useful to me than a referral.

---

## Tracking

Keep a simple table; five messages is not a campaign, it is five conversations.

| # | Who | Sent | Reply | What they said | Corpus case added? |
|---|---|---|---|---|---|
| 1 | | | | | |
| 2 | | | | | |
| 3 | | | | | |
| 4 | | | | | |
| 5 | | | | | |

After ten replies, do three things:

1. Add every new attack they described to `day07/corpus.py`.
2. Re-run `python bench.py` and update `docs/RESULTS.md`.
3. Write the three most common objections into the README, answered.

# Publishing checklist

Do these in order. Each line is a command you can copy, or an edit you can make
in two minutes. Nothing here requires a paid service.

## 1. Record the demo (30 min)

- Follow `docs/DEMO.md`; one take, large terminal font, no other windows.
- Save as `docs/demo.mp4`.
- Add to `README.md`, under "Watch it work":

```markdown
[Watch the 3-minute demo](docs/demo.mp4)
```

If GitHub rejects the file size (over 100 MB), upload the video to any host and
link that instead. A 3-minute 1080p screen recording is usually 15–40 MB.

## 2. Create the public repository

```bash
cd D:\Ai-agent
gh repo create toolgate --public --source . --remote origin --push \
  --description "Approval must bind to the arguments, not the tool name: an MCP gate for AI agent tool calls"
```

If you prefer the browser: create an empty repo on github.com, then:

```bash
git remote add origin https://github.com/<you>/toolgate.git
git branch -M main
git push -u origin main
```

## 3. Set topics and a description

Topics (GitHub → repo → About → gear):

```
mcp  ai-agents  security  guardrails  prompt-injection  human-in-the-loop  python
```

Description: the sentence above, unchanged. It is the whole pitch.

## 4. Make the first screen honest

Check, on the rendered GitHub page:

- the benchmark table is visible without scrolling far
- `python examples/demo.py` appears in Quickstart
- `docs/THREAT-MODEL.md` and `docs/RESULTS.md` are linked
- no claim of "secure", "certified", or "prevents prompt injection"

## 5. Publish the post (1 h)

- Post `docs/BLOG.md` on whichever platform you already use, or a GitHub Pages
  copy. Keep the title: *Approval must bind to arguments, not tool names.*
- Put the repository link at the top and bottom.
- Add one screenshot of the approval dialog.

## 6. Find five people who own agents (1 h)

Send this, short, no pitch deck:

> I built a small MCP gate that requires human approval for the exact arguments
> of a destructive tool call, and keeps a hash-chained log. It blocks 22/22
> attacks with 0/575 false blocks on ordinary work. Could you point out where it
> would break in your setup? Repo: <link>

Ask for criticism, not adoption. Criticism is what improves the threat model and
gives you the next three corpus cases.

## 7. Publish to PyPI (optional, 30 min)

The distribution name is **`toolgate-mcp`** because `toolgate` on PyPI already
belongs to another project (Toolgate SDK). The command and the import stay
`toolgate`, which is normal practice.

Build and check locally:

```bash
cd D:\Ai-agent
python -m build --no-isolation
python -m twine check dist/*
```

**Option A - trusted publishing, no secrets (recommended).** The repository ships
`.github/workflows/release.yml`, which publishes on any `v*` tag through OIDC.
One-time setup on PyPI: *Account → Publishing → Add a pending publisher* with

```
PyPI project name:  toolgate-mcp
owner:              JoelMoirangthem
repository:         toolgate
workflow name:      release.yml
environment:        pypi
```

Then release:

```bash
git tag v0.1.0
git push origin v0.1.0
```

**Option B - API token, one command.**

```bash
python -m twine upload dist/*     # username: __token__, password: your PyPI token
```

Verify:

```bash
pip install toolgate-mcp
toolgate --help
```

## 8. After the first ten responses

- Add every new attack they describe to `day07/corpus.py`.
- Re-run `python bench.py` and republish the table.
- Write down the three objections you hear most; answer them in the README.

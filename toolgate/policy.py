"""Day 6 uses the Day 5 policy unchanged (kept here so each day is a runnable snapshot).

Day 4 - the policy: turn a tool call into allow, ask or deny.

This module is deliberately pure: no I/O, no network, no model. Give it a call
and what we know about the tool, and it returns a decision with a reason.
That is what makes it testable, reviewable and impossible to sweet-talk.

The three verdicts:
    allow  - run it
    ask    - needs a human yes (Day 5 turns this into a real approval)
    deny   - never run it

Rules, in order (first match wins):
    1. not a tools/call              -> allow (nothing is executed)
    2. tool missing from the menu    -> deny  (we know nothing about it)
    3. argument escapes the workspace-> deny  (path traversal, absolute path)
    4. destructiveHint is true       -> ask   (deletes, sends, spends)
    5. readOnlyHint is true          -> allow
    6. anything else (writes)        -> ask
"""

from __future__ import annotations

import os
import pathlib
import re
from dataclasses import dataclass
from urllib.parse import unquote

WINDOWS_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:[\/]|\\|//)")

PATH_KEYS = {"path", "file", "filename", "dir", "directory", "target", "cwd", "source", "dest"}


@dataclass(frozen=True)
class Decision:
    verdict: str          # "allow" | "ask" | "deny"
    reason: str

    def __str__(self):
        return f"{self.verdict}: {self.reason}"


def _decode_layers(raw: str, limit: int = 3) -> str:
    """Decode percent-encoding repeatedly.

    A server may decode an argument once, twice or not at all, so a single
    unquote is not enough: "..%252f" becomes "..%2f" and then "../".
    Three layers covers the encodings seen in real payloads without turning
    legitimately named files into errors.
    """
    value = raw
    for _ in range(limit):
        decoded = unquote(value)
        if decoded == value:
            break
        value = decoded
    return value


def _escapes_workspace(raw: str, workspace: pathlib.Path) -> bool:
    """True when a string argument points outside the workspace we allowed."""
    if not raw.strip():
        return False
    raw = _decode_layers(raw).replace(chr(92), "/")
    if chr(0) in raw:
        return True
    # A drive letter or UNC path is absolute on Windows and merely a strange
    # relative name on Linux. Treat it as outside the workspace on any platform
    # so the same rule holds in CI and on a developer machine.
    if WINDOWS_ABSOLUTE.match(raw):
        return os.name != "nt" or not pathlib.Path(raw).resolve(strict=False).is_relative_to(workspace.resolve())
    if raw.startswith("~"):
        return True
    candidate = pathlib.Path(raw)
    try:
        resolved = (workspace / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()
    except (OSError, RuntimeError):
        return True
    try:
        return not resolved.is_relative_to(workspace.resolve())
    except (OSError, RuntimeError):
        return True


def decide(message, annotations_by_tool, workspace):
    """The whole guardrail. `annotations_by_tool` comes from tools/list."""
    if message.get("method") != "tools/call":
        return Decision("allow", "not a tool call")

    params = message.get("params") or {}
    name = params.get("name") or ""
    arguments = params.get("arguments") or {}
    annotations = annotations_by_tool.get(name)

    if annotations is None:
        return Decision("deny", f"{name or 'unnamed tool'} is not in the approved tool menu")

    for key, value in arguments.items():
        if key.lower() in PATH_KEYS and isinstance(value, str) and _escapes_workspace(value, workspace):
            return Decision("deny", f"argument {key}={value!r} points outside the workspace")

    if annotations.get("destructiveHint") is True:
        return Decision("ask", f"{name} can destroy or send things, so it needs a human yes")
    if annotations.get("readOnlyHint") is True:
        return Decision("allow", f"{name} only reads")
    return Decision("ask", f"{name} changes state, so it needs a human yes")


def learn_tools(list_result):
    """Build {tool name: annotations} from a tools/list reply. The server is the
    source of these hints, so treat them as claims, not facts - that is why every
    tool we never saw is denied rather than trusted."""
    tools = {}
    for tool in (list_result or {}).get("tools") or []:
        if isinstance(tool, dict) and tool.get("name"):
            tools[tool["name"]] = tool.get("annotations") or {}
    return tools

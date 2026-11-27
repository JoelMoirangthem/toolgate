"""Turn a tool call into allow, ask or deny - deterministically.

Deliberately pure: no I/O, no network, no model. Give it a call and what we know
about the tool, and it returns a decision with a reason. That is what makes it
testable, reviewable and impossible to sweet-talk.

The three verdicts:
    allow  - run it
    ask    - needs a human yes
    deny   - never run it

Rules, in order (first match wins):
    1. not a tools/call              -> allow (nothing is executed)
    2. malformed params/arguments     -> deny  (shape confusion)
    3. tool missing from the menu     -> deny  (we know nothing about it)
    4. a path argument escapes        -> deny  (traversal, absolute path)
    5. destructiveHint is true        -> ask   (deletes, sends, spends)
    6. readOnlyHint is true           -> allow
    7. anything else                  -> ask   (writes, unknown shapes)
"""

from __future__ import annotations

import os
import pathlib
import re
from dataclasses import dataclass
from urllib.parse import unquote

from .hashing import canonical

# Drive letters and UNC paths are absolute on Windows but look like odd relative
# names on Linux; both are treated as outside the workspace everywhere.
WINDOWS_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:/|//)")

PATH_KEYS = {
    "path", "paths", "file", "files", "filename", "file_path", "filepath",
    "dir", "directory", "folder", "target", "cwd", "source", "dest", "destination",
}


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
    if WINDOWS_ABSOLUTE.match(raw):
        return os.name != "nt" or not pathlib.Path(raw).resolve(strict=False).is_relative_to(workspace)
    if raw.startswith("~"):
        return True
    candidate = pathlib.Path(raw)
    try:
        resolved = (workspace / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()
    except (OSError, RuntimeError):
        return True
    try:
        return not resolved.is_relative_to(workspace)
    except (OSError, RuntimeError):
        return True


def _first_escape(arguments: dict, workspace: pathlib.Path):
    """(key, value) of the first path argument that leaves the workspace."""
    for key, value in arguments.items():
        if not isinstance(key, str) or key.lower() not in PATH_KEYS:
            continue
        values = value if isinstance(value, (list, tuple)) else [value]
        for item in values:
            if isinstance(item, str) and _escapes_workspace(item, workspace):
                return key, item
    return None


def decide(message, annotations_by_tool, workspace):
    """The whole guardrail. `annotations_by_tool` comes from tools/list."""
    if not isinstance(message, dict) or message.get("method") != "tools/call":
        return Decision("allow", "not a tool call")

    params = message.get("params")
    if not isinstance(params, dict):
        return Decision("deny", "tools/call without an object of params")
    name = params.get("name")
    arguments = params.get("arguments") or {}
    if not isinstance(name, str) or not name:
        return Decision("deny", "tools/call without a tool name")
    if not isinstance(arguments, dict):
        return Decision("deny", f"{name} arguments are not an object")

    annotations = (annotations_by_tool or {}).get(name)
    if not isinstance(annotations, dict):
        return Decision("deny", f"{name} is not in the approved tool menu")

    escape = _first_escape(arguments, pathlib.Path(workspace).resolve())
    if escape:
        key, value = escape
        return Decision("deny", f"argument {key}={value!r} points outside the workspace")

    if annotations.get("destructiveHint") is True:
        return Decision("ask", f"{name} can destroy or send things, so it needs a human yes")
    if annotations.get("readOnlyHint") is True:
        return Decision("allow", f"{name} only reads")
    return Decision("ask", f"{name} changes state, so it needs a human yes")


def learn_tools(list_result):
    """Build {tool name: annotations} from a tools/list reply.

    The server is the source of these hints, so treat them as claims, not facts:
    every tool we never saw is denied rather than trusted.
    """
    tools = {}
    raw = (list_result or {}).get("tools") if isinstance(list_result, dict) else None
    for tool in raw or []:
        if isinstance(tool, dict) and isinstance(tool.get("name"), str) and tool["name"]:
            annotations = tool.get("annotations")
            tools[tool["name"]] = annotations if isinstance(annotations, dict) else {}
    return tools


__all__ = ["Decision", "decide", "learn_tools", "canonical"]

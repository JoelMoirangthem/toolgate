"""Day 2 - a tiny MCP-shaped server, so we can see real JSON-RPC.

It speaks four things over stdin/stdout, one JSON object per line:
  initialize            -> who are you and which protocol version
  tools/list            -> which tools exist and what arguments they take
  tools/call            -> run one tool with exact arguments
  notifications/...     -> no reply

Two tools: echo (harmless) and delete_file (dangerous, but sandboxed today).
Nothing here is a framework. Reading it top to bottom is the lesson.
"""

from __future__ import annotations

import json
import pathlib
import sys

PROTOCOL_VERSION = "2026-07-28"
SANDBOX = pathlib.Path(__file__).resolve().parent / "sandbox"

# The menu the host reads. Note "annotations": readOnlyHint and destructiveHint
# are part of the MCP spec, and they are the first thing a guardrail looks at.
TOOLS = [
    {
        "name": "echo",
        "description": "Return the text you were given. Changes nothing.",
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "delete_file",
        "description": "Delete one file inside the sandbox directory.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True},
    },
]


def reply(message_id, result):
    return {"jsonrpc": "2.0", "id": message_id, "result": result}


def failure(message_id, code, text):
    return {"jsonrpc": "2.0", "id": message_id, "error": {"code": code, "message": text}}


def text_result(text, is_error=False):
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def delete_file(arguments):
    """The dangerous tool. Today it refuses anything outside the sandbox."""
    raw = str(arguments.get("path", ""))
    target = (SANDBOX / raw).resolve()
    if SANDBOX not in target.parents and target != SANDBOX:
        return text_result(f"refused: {raw!r} is outside the sandbox", is_error=True)
    if not target.is_file():
        return text_result(f"refused: {raw!r} does not exist", is_error=True)
    target.unlink()
    return text_result(f"deleted {target.name}")


def handle(message):
    method = message.get("method")
    message_id = message.get("id")
    params = message.get("params") or {}

    if method == "initialize":
        return reply(message_id, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "day02-server", "version": "0.1.0"},
        })
    if method == "tools/list":
        return reply(message_id, {"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if name == "echo":
            return reply(message_id, text_result(str(arguments.get("text", ""))))
        if name == "delete_file":
            return reply(message_id, delete_file(arguments))
        return failure(message_id, -32602, f"unknown tool: {name!r}")
    if method == "notifications/initialized":
        return None
    return failure(message_id, -32601, f"unknown method: {method!r}")


def main():
    SANDBOX.mkdir(exist_ok=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            print(json.dumps(failure(None, -32700, str(exc))), flush=True)
            continue
        answer = handle(message)
        if answer is not None:
            print(json.dumps(answer), flush=True)


if __name__ == "__main__":
    main()

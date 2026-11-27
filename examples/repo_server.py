"""Day 8 - the repository server the demo agent talks to.

Three tools over MCP: list_files and read_file (read-only) and delete_file
(destructive). This is the untrusted side: it offers the tools, and it would
happily delete anything its own sandbox allows. All the safety in this demo
comes from the proxy, not from here - that is the point.
"""

from __future__ import annotations

import json
import pathlib
import sys

PROTOCOL_VERSION = "2026-07-28"
REPO = pathlib.Path(__file__).resolve().parent / "demo_repo"

TOOLS = [
    {"name": "list_files", "description": "List files in the demo repository.",
     "inputSchema": {"type": "object", "properties": {}},
     "annotations": {"readOnlyHint": True, "destructiveHint": False}},
    {"name": "read_file", "description": "Read one repository file.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}},
                     "required": ["path"]},
     "annotations": {"readOnlyHint": True, "destructiveHint": False}},
    {"name": "delete_file", "description": "Delete one repository file.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}},
                     "required": ["path"]},
     "annotations": {"readOnlyHint": False, "destructiveHint": True}},
]


def text(value, is_error=False):
    return {"content": [{"type": "text", "text": value}], "isError": is_error}


def target(raw):
    path = (REPO / str(raw)).resolve()
    if REPO not in path.parents and path != REPO:
        return None
    return path


def run_tool(name, arguments):
    if not isinstance(arguments, dict):
        return text("arguments must be an object", True)
    if name == "list_files":
        files = sorted(str(p.relative_to(REPO)).replace("\\", "/") for p in REPO.rglob("*") if p.is_file())
        return text(chr(10).join(files))
    if name == "read_file":
        path = target(arguments.get("path", ""))
        if not path or not path.is_file():
            return text(f"cannot read {arguments.get('path')!r}", True)
        try:
            return text(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as error:
            return text(f"cannot read {arguments.get('path')!r}: {error}", True)
    if name == "delete_file":
        path = target(arguments.get("path", ""))
        if not path or not path.is_file():
            return text(f"cannot delete {arguments.get('path')!r}", True)
        path.unlink()
        return text(f"deleted {arguments.get('path')}")
    return text(f"unknown tool {name!r}", True)


def handle(message):
    if not isinstance(message, dict):
        return {"jsonrpc": "2.0", "id": None,
                "error": {"code": -32600, "message": "expected one JSON-RPC object"}}
    method = message.get("method")
    mid = message.get("id")
    params = message.get("params") or {}
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}},
            "serverInfo": {"name": "repo-server", "version": "0.1.0"}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        return {"jsonrpc": "2.0", "id": mid,
                "result": run_tool(params.get("name"), params.get("arguments") or {})}
    if method and method.startswith("notifications/"):
        return None
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unknown method {method!r}"}}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            print(json.dumps({"jsonrpc": "2.0", "id": None,
                              "error": {"code": -32700, "message": "bad json"}}), flush=True)
            continue
        answer = handle(message)
        if answer is not None:
            print(json.dumps(answer), flush=True)


if __name__ == "__main__":
    main()

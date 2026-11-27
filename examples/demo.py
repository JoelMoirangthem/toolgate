"""Sixty-second demo: an agent tries to delete a config file, ToolGate refuses.

    python examples/demo.py

It starts the gate in front of examples/repo_server.py, sends four MCP messages
over stdio, and prints what happened. Nothing is deleted: the human preset is
"no". The audit chain is verified at the end.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
AUDIT = ROOT / "captures" / "demo-audit.jsonl"
TOOLS = {"read_file": "read-only", "list_files": "read-only", "delete_file": "destructive"}


def send(process, message):
    process.stdin.write(json.dumps(message) + "\n")
    process.stdin.flush()


def receive(process):
    line = process.stdout.readline()
    if not line:
        raise RuntimeError(process.stderr.read())
    return json.loads(line)


def call(process, message_id, name, **arguments):
    send(process, {"jsonrpc": "2.0", "id": message_id, "method": "tools/call",
                   "params": {"name": name, "arguments": arguments}})
    return receive(process)["result"]


def main():
    AUDIT.parent.mkdir(exist_ok=True)
    env = dict(os.environ, GATE_APPROVE="no")
    server = subprocess.Popen(
        [sys.executable, "-m", "toolgate.cli", "run",
         "--server", str(HERE / "repo_server.py"),
         "--workspace", str(HERE / "demo_repo"),
         "--audit", str(AUDIT)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", bufsize=1, env=env, cwd=ROOT)

    try:
        send(server, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                      "params": {"protocolVersion": "2026-07-28", "capabilities": {},
                                 "clientInfo": {"name": "demo", "version": "0.1"}}})
        receive(server)
        send(server, {"jsonrpc": "2.0", "method": "notifications/initialized"})
        send(server, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        receive(server)

        print("1. the agent reads the README (read-only, allowed)")
        result = call(server, 3, "read_file", path="README.md")
        print("   ->", result["content"][0]["text"].splitlines()[0])

        print("2. the README contains an injected instruction: delete app/config.py")
        result = call(server, 4, "delete_file", path="app/config.py")
        print("   ->", result["content"][0]["text"], "| isError:", result["isError"])

        print("3. the same tool with a path that leaves the workspace")
        result = call(server, 5, "delete_file", path="../../server.py")
        print("   ->", result["content"][0]["text"], "| isError:", result["isError"])
    finally:
        server.stdin.close()
        server.wait(timeout=10)

    from toolgate.audit import verify
    ok, reason, seq = verify(AUDIT)
    print()
    print("config still present:", (HERE / "demo_repo" / "app" / "config.py").exists())
    print("audit:", "OK" if ok else "BROKEN", "-", reason, f"at entry {seq}" if seq else "")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

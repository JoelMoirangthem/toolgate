"""Day 3 - the proxy: a program that sits in the pipe and changes nothing... yet.

                client.py  --->  proxy.py  --->  server.py
                           <---           <---

It reads JSON-RPC lines from its stdin (the host), forwards them to the server,
and forwards the server's replies back. Every message is logged with a decision:

    forward  - passed through untouched
    block    - refused here, never sent to the server

GATE_MODE=observe  (default) forwards everything; use this to prove the proxy is
                   invisible. The transcript must be identical to a direct run.
GATE_MODE=deny     refuses destructive tools. The server never sees the call.

Run:  GATE_MODE=deny python proxy.py --server ../day02/server.py
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import threading

HERE = pathlib.Path(__file__).resolve().parent
LOCK = threading.Lock()
LOG = []  # every decision, written to captures/proxy.jsonl at exit


def emit(message):
    """Write one JSON message to the host, safely from either thread."""
    line = json.dumps(message)
    with LOCK:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


def record(decision, reason, message):
    LOG.append({
        "decision": decision,
        "reason": reason,
        "tool": ((message.get("params") or {}).get("name")),
        "arguments": ((message.get("params") or {}).get("arguments")),
        "id": message.get("id"),
    })


def refusal(message, reason):
    """A refused call is still a normal MCP result, so the agent keeps working."""
    return {
        "jsonrpc": "2.0",
        "id": message.get("id"),
        "result": {
            "content": [{"type": "text", "text": "blocked by ToolGate: " + reason}],
            "isError": True,
        },
    }


def decide(message, mode):
    """The whole guardrail, for now: name-based deny of destructive tools."""
    if message.get("method") != "tools/call":
        return "forward", "not a tool call"
    name = (message.get("params") or {}).get("name", "")
    if mode == "deny" and name in {"delete_file", "send_email", "run_shell"}:
        return "block", f"{name} is destructive and needs approval"
    return "forward", "allowed by policy"


def pump_server_to_host(server):
    """Server replies are forwarded verbatim, in the server thread."""
    for line in server.stdout:
        line = line.strip()
        if not line:
            continue
        try:
            emit(json.loads(line))
        except json.JSONDecodeError:
            sys.stdout.write(line + "\n")
            sys.stdout.flush()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", default=str(HERE.parent / "day02" / "server.py"))
    args = parser.parse_args()

    mode = os.getenv("GATE_MODE", "observe")
    server = subprocess.Popen(
        [sys.executable, args.server],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", bufsize=1,
    )
    threading.Thread(target=pump_server_to_host, args=(server,), daemon=True).start()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            emit({"jsonrpc": "2.0", "id": None,
                  "error": {"code": -32700, "message": str(exc)}})
            continue

        decision, reason = decide(message, mode)
        record(decision, reason, message)
        if decision == "block":
            emit(refusal(message, reason))
            continue
        if server.poll() is not None:
            emit({"jsonrpc": "2.0", "id": message.get("id"),
                  "error": {"code": -32603, "message": "server exited"}})
            continue
        server.stdin.write(line + "\n")
        server.stdin.flush()

    server.stdin.close()
    server.wait(timeout=5)
    out = HERE / "captures"
    out.mkdir(exist_ok=True)
    (out / ("proxy-" + mode + ".jsonl")).write_text(
        "\n".join(json.dumps(entry) for entry in LOG) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

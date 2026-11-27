"""Day 4 - the proxy now uses the policy instead of a hard-coded name list.

New compared with Day 3:
  * it reads the tools/list reply and remembers each tool's annotations
  * it asks policy.decide() for allow / ask / deny
  * a refused call is never forwarded to the server

Run from day02:  python client.py ../day04/proxy.py
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from policy import decide, learn_tools  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
LOCK = threading.Lock()
LOG = []
STATE = {"annotations": {}}
WORKSPACE = (HERE / "workspace")


def emit(message):
    with LOCK:
        sys.stdout.write(json.dumps(message) + "\n")
        sys.stdout.flush()


def refusal(message, decision):
    return {
        "jsonrpc": "2.0",
        "id": message.get("id"),
        "result": {
            "content": [{"type": "text", "text": f"blocked by ToolGate ({decision.verdict}): {decision.reason}"}],
            "isError": True,
        },
    }


def answer_without_server(message, decision):
    """ask and deny both stop the call today; Day 5 gives 'ask' a real dialog."""
    LOG.append({"id": message.get("id"), "tool": (message.get("params") or {}).get("name"),
                "arguments": (message.get("params") or {}).get("arguments"),
                "verdict": decision.verdict, "reason": decision.reason})
    emit(refusal(message, decision))


def pump_server_to_host(server):
    for line in server.stdout:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            with LOCK:
                sys.stdout.write(line + "\n"); sys.stdout.flush()
            continue
        result = message.get("result")
        if isinstance(result, dict) and "tools" in result:
            STATE["annotations"].update(learn_tools(result))
        emit(message)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", default=str(HERE.parent / "day02" / "server.py"))
    args = parser.parse_args()
    WORKSPACE.mkdir(exist_ok=True)

    server = subprocess.Popen([sys.executable, args.server], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, encoding="utf-8", bufsize=1)
    threading.Thread(target=pump_server_to_host, args=(server,), daemon=True).start()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            emit({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "bad json"}})
            continue

        decision = decide(message, STATE["annotations"], WORKSPACE)
        if decision.verdict != "allow" and message.get("method") == "tools/call":
            answer_without_server(message, decision)
            continue
        if server.poll() is not None:
            emit({"jsonrpc": "2.0", "id": message.get("id"),
                  "error": {"code": -32603, "message": "server exited"}})
            continue
        server.stdin.write(line + "\n")
        server.stdin.flush()

    server.stdin.close()
    server.wait(timeout=5)
    out = HERE / "captures"; out.mkdir(exist_ok=True)
    (out / "decisions.jsonl").write_text("\n".join(json.dumps(e) for e in LOG) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

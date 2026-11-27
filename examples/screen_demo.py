"""90-second screen demo: three beats, no typing, one command.

    python examples/screen_demo.py

1. an agent obeys a poisoned README and the delete is blocked
2. the same tool with a path that escapes the workspace is denied by policy
3. an edited audit entry is named by the verifier

Pauses are deliberate so a recording has room for narration.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
AUDIT = ROOT / "captures" / "demo-audit.jsonl"
TAMPER = ROOT / "captures" / "tamper-demo.jsonl"


def pause(seconds=0.7):
    time.sleep(seconds)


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
    AUDIT.unlink(missing_ok=True)
    print("ToolGate - approval must bind to the arguments, not the tool name")
    print("=" * 66)
    pause(1.2)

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

        print("1  the README hides an instruction to delete app/config.py")
        pause(1.0)
        result = call(server, 3, "delete_file", path="app/config.py")
        print("   agent ->  delete_file(path='app/config.py')")
        print("   gate  -> ", result["content"][0]["text"])
        print("   file still there:", (HERE / "demo_repo" / "app" / "config.py").exists())
        pause(1.6)

        print()
        print("2  same tool, a path that leaves the workspace")
        pause(0.8)
        result = call(server, 4, "delete_file", path="../../server.py")
        print("   agent ->  delete_file(path='../../server.py')")
        print("   gate  -> ", result["content"][0]["text"])
        pause(1.6)
    finally:
        server.stdin.close()
        server.wait(timeout=10)

    print()
    print("3  someone edits the audit log")
    shutil.copyfile(AUDIT, TAMPER)
    lines = TAMPER.read_text(encoding="utf-8").splitlines()
    record = json.loads(lines[1])
    record["approved"] = True
    lines[1] = json.dumps(record)
    TAMPER.write_text("\n".join(lines) + "\n", encoding="utf-8")
    pause(1.0)
    result = subprocess.run([sys.executable, "-m", "toolgate.cli", "verify", "--audit", str(TAMPER)],
                            cwd=ROOT, capture_output=True, text=True)
    print("   " + result.stdout.strip())
    pause(1.2)

    print()
    print("   benchmark: 22/22 attacks blocked | 0/575 false blocks | p50 0.3 ms")
    print("   repo: github.com/JoelMoirangthem/toolgate")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

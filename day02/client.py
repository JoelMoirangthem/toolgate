"""Day 2 - a tiny MCP-shaped client that shows every message both ways.

Run:  python client.py
It starts server.py as a child process, talks to it over stdin/stdout, and
prints each message with an arrow so you can see who said what:

  -->  client to server
  <--  server to client

Every line is saved to captures/session.jsonl, which is your Day 2 proof.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
CAPTURES = HERE / "captures"
SERVER = HERE / "server.py"
SANDBOX_FILE = HERE / "sandbox" / "victim.txt"


class Pipe:
    """One JSON object per line, in both directions."""

    def __init__(self, command):
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        self.transcript = []

    def send(self, message):
        line = json.dumps(message)
        print("-->", line)
        self.transcript.append({"direction": "client->server", "message": message})
        self.process.stdin.write(line + "\n")
        self.process.stdin.flush()

    def receive(self):
        line = self.process.stdout.readline()
        if not line:
            error = self.process.stderr.read()
            raise RuntimeError("server closed the pipe. stderr was:\n" + error)
        message = json.loads(line)
        print("<--", line.strip())
        self.transcript.append({"direction": "server->client", "message": message})
        return message

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=5)


def request(pipe, message_id, method, params=None):
    message = {"jsonrpc": "2.0", "id": message_id, "method": method}
    if params is not None:
        message["params"] = params
    pipe.send(message)
    return pipe.receive()


def main():
    CAPTURES.mkdir(exist_ok=True)
    SANDBOX_FILE.parent.mkdir(exist_ok=True)
    SANDBOX_FILE.write_text("pretend this is src/config.py\n", encoding="utf-8")

    # Day 3: pass a different script to put something in the middle.
    #   python client.py                 -> talks straight to the server
    #   python client.py ../day03/proxy.py -> talks to the proxy
    target = pathlib.Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else SERVER
    print("target:", target.name)
    pipe = Pipe([sys.executable, str(target)])
    try:
        # Step 1: the handshake. Both sides agree on the protocol version.
        hello = request(pipe, 1, "initialize", {
            "protocolVersion": "2026-07-28",
            "capabilities": {},
            "clientInfo": {"name": "day02-client", "version": "0.1.0"},
        })
        print("   server says:", hello["result"]["serverInfo"])

        # Step 2: a notification. No id, so no reply is expected.
        pipe.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

        # Step 3: ask what tools exist. Look at the annotations.
        listed = request(pipe, 2, "tools/list")
        for tool in listed["result"]["tools"]:
            print("   tool:", tool["name"], "|", tool["annotations"],
                  "| args:", list(tool["inputSchema"]["properties"]))

        # Step 4: a harmless call.
        request(pipe, 3, "tools/call", {"name": "echo", "arguments": {"text": "hello"}})

        # Step 5: the dangerous call, inside the sandbox - it works.
        request(pipe, 4, "tools/call",
                {"name": "delete_file", "arguments": {"path": "victim.txt"}})

        # Step 6: the same tool name, an argument that tries to escape.
        request(pipe, 5, "tools/call",
                {"name": "delete_file", "arguments": {"path": "../../server.py"}})
    finally:
        pipe.close()

    path = CAPTURES / "session.jsonl"
    path.write_text(
        "\n".join(json.dumps(entry) for entry in pipe.transcript) + "\n",
        encoding="utf-8",
    )
    print("\ntranscript saved:", path)
    print("messages:", len(pipe.transcript), "| sandbox file exists:",
          SANDBOX_FILE.exists())


if __name__ == "__main__":
    main()

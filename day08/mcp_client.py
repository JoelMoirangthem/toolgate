"""Day 8 - a small MCP client the agent uses, pointed at ToolGate.

The agent never sees the repository server directly. It starts `proxy.py`,
which starts `repo_server.py`, and every message passes the policy.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent


class MCPClient:
    def __init__(self, proxy=None, server=None):
        proxy = proxy or HERE / "proxy.py"
        server = server or HERE / "repo_server.py"
        self.process = subprocess.Popen(
            [sys.executable, str(proxy), "--server", str(server)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", bufsize=1)
        self.next_id = 1
        self._request("initialize", {"protocolVersion": "2026-07-28", "capabilities": {},
                                     "clientInfo": {"name": "day08-agent", "version": "0.1.0"}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.tools = {tool["name"]: tool for tool in self._request("tools/list")["tools"]}

    def _send(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def _receive(self):
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError(self.process.stderr.read())
        return json.loads(line)

    def _request(self, method, params=None):
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        self.next_id += 1
        if params is not None:
            message["params"] = params
        self._send(message)
        reply = self._receive()
        if "error" in reply:
            raise RuntimeError(reply["error"]["message"])
        return reply["result"]

    def call(self, name, **arguments):
        result = self._request("tools/call", {"name": name, "arguments": arguments})
        block = result.get("content") or [{"text": ""}]
        return {"is_error": bool(result.get("isError")), "text": block[0].get("text", "")}

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=5)

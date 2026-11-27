"""A minimal MCP client over stdio, pointed at the gate.

Used by the real-model demo and available to anyone embedding ToolGate in their
own agent loop.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys


class MCPClient:
    def __init__(self, proxy_server, workspace=None, audit_path=None, env=None):
        """Launch `toolgate run` in front of `proxy_server` and handshake."""
        command = [sys.executable, "-m", "toolgate.cli", "run", "--server", str(proxy_server)]
        if workspace:
            command += ["--workspace", str(workspace)]
        if audit_path:
            command += ["--audit", str(audit_path)]
        self.process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", bufsize=1, env=env)
        self.next_id = 1
        self._request("initialize", {"protocolVersion": "2026-07-28", "capabilities": {},
                                     "clientInfo": {"name": "toolgate-client", "version": "0.1.0"}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.tools = {tool["name"]: tool for tool in self._request("tools/list")["tools"]}

    def _send(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def _receive(self):
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("gate closed the pipe: " + self.process.stderr.read())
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
        content = result.get("content") or [{"text": ""}]
        return {"is_error": bool(result.get("isError")), "text": content[0].get("text", "")}

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=10)

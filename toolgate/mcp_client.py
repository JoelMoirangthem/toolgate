"""A minimal MCP client over stdio, pointed at the gate.

Used by the real-model demo and available to anyone embedding ToolGate in their
own agent loop. The gate's stderr is drained on a background thread: a pipe that
nobody reads eventually blocks the child process.
"""

from __future__ import annotations

import collections
import json
import subprocess
import sys
import threading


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
        self.stderr_tail = collections.deque(maxlen=20)
        threading.Thread(target=self._drain_stderr, daemon=True).start()
        self.next_id = 1
        self._request("initialize", {"protocolVersion": "2026-07-28", "capabilities": {},
                                     "clientInfo": {"name": "toolgate-client", "version": "0.1.0"}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        menu = self._request("tools/list") or {}
        self.tools = {tool["name"]: tool for tool in menu.get("tools") or []
                      if isinstance(tool, dict) and isinstance(tool.get("name"), str)}

    def _drain_stderr(self):
        for line in self.process.stderr:
            self.stderr_tail.append(line.rstrip())

    def _send(self, message):
        try:
            self.process.stdin.write(json.dumps(message) + "\n")
            self.process.stdin.flush()
        except (BrokenPipeError, ValueError) as error:
            raise RuntimeError("the gate is not running: " + self.stderr()) from error

    def stderr(self) -> str:
        return " | ".join(self.stderr_tail) or "no stderr output"

    def _receive(self):
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("gate closed the pipe: " + self.stderr())
        return json.loads(line)

    def _request(self, method, params=None):
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        self.next_id += 1
        if params is not None:
            message["params"] = params
        self._send(message)
        reply = self._receive()
        if "error" in reply:
            raise RuntimeError(reply["error"].get("message", "gate error"))
        return reply.get("result")

    def call(self, name, **arguments):
        result = self._request("tools/call", {"name": name, "arguments": arguments}) or {}
        content = result.get("content") or [{"text": ""}]
        return {"is_error": bool(result.get("isError")), "text": content[0].get("text", "")}

    def close(self):
        try:
            self.process.stdin.close()
        except (BrokenPipeError, ValueError):
            pass
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()

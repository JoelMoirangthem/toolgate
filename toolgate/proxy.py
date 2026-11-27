"""The stdio proxy: policy, approval, audit, and refusals the agent can read.

The gate sits between a host and one tool server, speaking JSON-RPC on stdin and
stdout. Every `tools/call` is decided here; other messages pass through.

Failure policy: if the gate cannot decide, or the server dies, the caller gets a
normal JSON-RPC error and the process stays alive. A gate that crashes is a gate
that silently stops protecting anyone.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import threading

from .approval import ApprovalStore, new_ticket
from .approval_ui import ask_human
from .audit import AuditLog
from .policy import decide, learn_tools

LOCK = threading.Lock()


class Proxy:
    def __init__(self, server_path, workspace=None, audit_path=None):
        self.server_path = pathlib.Path(server_path).resolve()
        if not self.server_path.is_file():
            raise FileNotFoundError(f"tool server not found: {self.server_path}")
        self.workspace = pathlib.Path(workspace or "workspace").resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.audit = AuditLog(audit_path or "captures/audit.jsonl")
        self.store = ApprovalStore()
        self.state = {"annotations": {}, "tools": {}}
        self.out = sys.stdout
        self.server = None

    # ---- transport -----------------------------------------------------
    def emit(self, message):
        with LOCK:
            self.out.write(json.dumps(message) + "\n")
            self.out.flush()

    def send_server(self, line):
        if self.server is None or self.server.poll() is not None:
            return False
        try:
            self.server.stdin.write(line + "\n")
            self.server.stdin.flush()
            return True
        except (BrokenPipeError, ValueError):
            return False

    def refusal(self, message, verdict, reason):
        return {"jsonrpc": "2.0", "id": message.get("id") if isinstance(message, dict) else None,
                "result": {"content": [{"type": "text", "text": f"blocked by ToolGate ({verdict}): {reason}"}],
                           "isError": True}}

    def record(self, event, message, **fields):
        params = (message.get("params") if isinstance(message, dict) else None) or {}
        self.audit.append(event, id=message.get("id") if isinstance(message, dict) else None,
                          tool=params.get("name"), arguments=params.get("arguments"), **fields)

    def remember_tools(self, result):
        """Cache the menu so annotations can be trusted per tool."""
        self.state["annotations"].update(learn_tools(result))
        tools = result.get("tools") if isinstance(result, dict) else None
        for tool in tools or []:
            if isinstance(tool, dict) and isinstance(tool.get("name"), str):
                self.state["tools"][tool["name"]] = tool

    # ---- approval dialog ----------------------------------------------
    def ask_human(self, ticket, tool, arguments) -> bool:
        return ask_human(ticket, tool, arguments)

    # ---- main loop -----------------------------------------------------
    def pump(self, server):
        try:
            for line in server.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    with LOCK:
                        self.out.write(line + "\n")
                        self.out.flush()
                    continue
                result = message.get("result") if isinstance(message, dict) else None
                if isinstance(result, dict) and "tools" in result:
                    self.remember_tools(result)
                self.emit(message)
        except Exception as error:  # never die silently on a malformed server
            print(f"toolgate: server stream ended: {error}", file=sys.stderr, flush=True)

    def serve(self, stdin=None):
        stdin = stdin or sys.stdin
        self.server = subprocess.Popen(
            [sys.executable, str(self.server_path)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=None,
            text=True, encoding="utf-8", bufsize=1)
        threading.Thread(target=self.pump, args=(self.server,), daemon=True).start()

        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                self.emit({"jsonrpc": "2.0", "id": None,
                           "error": {"code": -32700, "message": "bad json"}})
                continue

            if not isinstance(message, dict) or message.get("method") != "tools/call":
                if not self.send_server(line):
                    self.emit({"jsonrpc": "2.0",
                               "id": message.get("id") if isinstance(message, dict) else None,
                               "error": {"code": -32603, "message": "tool server is not running"}})
                continue

            try:
                decision = decide(message, self.state["annotations"], self.workspace)
            except Exception as error:  # fail closed, keep the gate alive
                self.record("error", message, verdict="deny", approved=False, reason=str(error))
                self.emit(self.refusal(message, "internal error", "the gate could not decide this call"))
                continue

            if decision.verdict == "deny":
                self.record("decision", message, verdict="deny", approved=False, reason=decision.reason)
                self.emit(self.refusal(message, "deny", decision.reason))
                continue

            params = message.get("params") or {}
            name = params.get("name") or ""
            arguments = params.get("arguments") or {}
            tool = self.state["tools"].get(name) or {"name": name}

            if decision.verdict == "ask":
                ticket = new_ticket(tool, arguments)
                self.store.remember(ticket)
                approved = self.ask_human(ticket, tool, arguments)
                self.record("decision", message, verdict="ask", approved=approved,
                            token=ticket.token, reason=decision.reason)
                if not approved:
                    self.emit(self.refusal(message, "denied by human", decision.reason))
                    continue
                ok, why = self.store.consume(ticket, tool, arguments)
                self.record("ticket", message, verdict="ticket", approved=ok, reason=why)
                if not ok:
                    self.emit(self.refusal(message, "ticket", why))
                    continue

            self.record("decision", message, verdict="allow", approved=True, reason=decision.reason)
            if not self.send_server(line):
                self.emit({"jsonrpc": "2.0", "id": message.get("id"),
                           "error": {"code": -32603, "message": "tool server exited before the call"}})

        if self.server and self.server.stdin:
            try:
                self.server.stdin.close()
            except (BrokenPipeError, ValueError):
                pass
        if self.server and self.server.poll() is None:
            try:
                self.server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.server.kill()

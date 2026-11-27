"""The proxy: policy, approval, audit, and a refusal the agent can understand."""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import threading

from .approval import ApprovalStore, new_ticket
from .approval_ui import ask_human
from .audit import AuditLog
from .confirm import suffix_ok
from .policy import decide, learn_tools

LOCK = threading.Lock()


class Proxy:
    def __init__(self, server_path, workspace=None, audit_path=None):
        self.server_path = pathlib.Path(server_path).resolve()
        self.workspace = pathlib.Path(workspace or "workspace").resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.audit_path = pathlib.Path(audit_path or "captures/audit.jsonl")
        self.audit = AuditLog(self.audit_path)
        self.store = ApprovalStore()
        self.state = {"annotations": {}, "tools": {}}
        self.out = sys.stdout
        self.errors = sys.stderr

    # ---- transport -----------------------------------------------------
    def emit(self, message):
        with LOCK:
            self.out.write(json.dumps(message) + "\n")
            self.out.flush()

    def refusal(self, message, verdict, reason):
        return {"jsonrpc": "2.0", "id": message.get("id"), "result": {
            "content": [{"type": "text", "text": f"blocked by ToolGate ({verdict}): {reason}"}],
            "isError": True}}

    def record(self, event, message, **fields):
        params = message.get("params") or {}
        self.audit.append(event, id=message.get("id"), tool=params.get("name"),
                          arguments=params.get("arguments"), **fields)

    # ---- approval dialog ----------------------------------------------
    def ask_human(self, ticket, tool, arguments) -> bool:
        return ask_human(ticket, tool, arguments)

    # ---- main loop -----------------------------------------------------
    def pump(self, server):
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
            result = message.get("result")
            if isinstance(result, dict) and "tools" in result:
                self.state["annotations"].update(learn_tools(result))
                for tool in result["tools"]:
                    self.state["tools"][tool["name"]] = tool
            self.emit(message)

    def serve(self, stdin=None):
        stdin = stdin or sys.stdin
        server = subprocess.Popen([sys.executable, str(self.server_path)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1)
        threading.Thread(target=self.pump, args=(server,), daemon=True).start()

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

            if message.get("method") != "tools/call":
                server.stdin.write(line + "\n")
                server.stdin.flush()
                continue

            params = message.get("params") or {}
            name = params.get("name") or ""
            arguments = params.get("arguments") or {}
            tool = self.state["tools"].get(name) or {"name": name}
            decision = decide(message, self.state["annotations"], self.workspace)

            if decision.verdict == "deny":
                self.record("decision", message, verdict="deny", approved=False, reason=decision.reason)
                self.emit(self.refusal(message, "deny", decision.reason))
                continue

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
            server.stdin.write(line + "\n")
            server.stdin.flush()

        server.stdin.close()
        server.wait(timeout=5)

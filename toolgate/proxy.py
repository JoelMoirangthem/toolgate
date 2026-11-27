"""The proxy: policy, approval, audit, and a refusal the agent can understand."""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import threading

from .approval import ApprovalStore, new_ticket
from .audit import AuditLog
from .confirm import suffix_ok
from .policy import decide, learn_tools

NEWLINE = chr(10)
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
        preset = os.getenv("GATE_APPROVE")
        if preset:
            return preset.lower() == "yes"
        typed = os.getenv("GATE_TYPED")
        if typed is not None:
            return suffix_ok(typed, ticket.token)
        try:
            import tkinter as tk
        except Exception:
            return False

        root = tk.Tk()
        root.withdraw()
        win = tk.Toplevel(root)
        win.title("ToolGate approval")
        win.attributes("-topmost", True)
        win.configure(bg="#0f172a", padx=18, pady=14)
        answer = {"approved": False, "closed": False}

        details = NEWLINE.join([
            "tool:      " + str(tool.get("name")),
            "arguments: " + json.dumps(arguments, ensure_ascii=False),
            "approval:  " + ticket.token,
            "expires:   " + str(int(max(0, ticket.seconds_left()))) + "s",
        ])
        tk.Label(win, text="Allow this action once?", bg="#0f172a", fg="#e2e8f0",
                 font=("Segoe UI", 12, "bold")).pack(anchor="w")
        tk.Label(win, text=details, bg="#0f172a", fg="#94a3b8", justify="left",
                 font=("Consolas", 9)).pack(anchor="w", pady=8)
        tk.Label(win, text="Type the last 4 characters of the approval code:",
                 bg="#0f172a", fg="#cbd5e1", font=("Segoe UI", 9)).pack(anchor="w")
        entry = tk.Entry(win, bg="#1e293b", fg="#e2e8f0", insertbackground="#e2e8f0",
                         font=("Consolas", 11), bd=0)
        entry.pack(fill="x", pady=(4, 8), ipady=5)
        entry.focus_force()
        status = tk.Label(win, text="", bg="#0f172a", fg="#f87171", font=("Segoe UI", 8))
        status.pack(anchor="w")

        def finish(approved):
            if answer["closed"]:
                return
            answer["approved"] = approved
            answer["closed"] = True
            win.destroy()

        def attempt():
            if suffix_ok(entry.get(), ticket.token):
                finish(True)
            else:
                status.config(text="That code does not match. Look at the approval code above.")
                entry.delete(0, "end")

        row = tk.Frame(win, bg="#0f172a")
        row.pack(fill="x", pady=(6, 0))
        tk.Button(row, text="Approve once", command=attempt, bg="#22c55e", fg="#052e16",
                  font=("Segoe UI", 9, "bold"), bd=0, padx=12, pady=6).pack(side="left")
        tk.Button(row, text="Deny (Esc)", command=lambda: finish(False), bg="#334155",
                  fg="#e2e8f0", font=("Segoe UI", 9), bd=0, padx=12, pady=6).pack(side="left", padx=8)

        win.bind("<Return>", lambda _event: attempt())
        win.bind("<Escape>", lambda _event: finish(False))
        win.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        win.deiconify()
        win.lift()
        win.focus_force()
        win.update()
        win.after(max(1, int(ticket.seconds_left() * 1000)), lambda: finish(False))
        win.wait_window()
        root.destroy()
        return answer["approved"]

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

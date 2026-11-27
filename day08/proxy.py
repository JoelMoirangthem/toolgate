"""Day 6 - the proxy writes a tamper-evident record and asks for a typed yes.

Changes from Day 5:
  * every decision goes into captures/audit.jsonl as a hash-chained entry
  * approving requires typing the last 4 characters of the token, so a stray
    click cannot approve anything
  * `python audit.py captures/audit.jsonl` verifies the chain afterwards

Automation hooks (lesson runs only):
  GATE_APPROVE=yes|no   skip the dialog
  GATE_TYPED=<text>     pretend this was typed into the confirmation field
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from approval import ApprovalStore, new_ticket  # noqa: E402
from audit import AuditLog  # noqa: E402
from confirm import suffix_ok  # noqa: E402
from policy import decide, learn_tools  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
LOCK = threading.Lock()
STATE = {"annotations": {}, "tools": {}}
WORKSPACE = HERE / "workspace"
STORE = ApprovalStore()
NEWLINE = chr(10)
CAPTURES = HERE / "captures"
CAPTURES.mkdir(exist_ok=True)
AUDIT = AuditLog(CAPTURES / "audit.jsonl")


def emit(message):
    with LOCK:
        sys.stdout.write(json.dumps(message) + "\n")
        sys.stdout.flush()


def refusal(message, verdict, reason):
    return {"jsonrpc": "2.0", "id": message.get("id"), "result": {
        "content": [{"type": "text", "text": f"blocked by ToolGate ({verdict}): {reason}"}],
        "isError": True}}


def record(event, message, **fields):
    params = message.get("params") or {}
    AUDIT.append(event, id=message.get("id"), tool=params.get("name"),
                 arguments=params.get("arguments"), **fields)


def ask_human(ticket, tool, arguments) -> bool:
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


def pump_server_to_host(server):
    for line in server.stdout:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            with LOCK:
                sys.stdout.write(line + "\n")
                sys.stdout.flush()
            continue
        result = message.get("result")
        if isinstance(result, dict) and "tools" in result:
            STATE["annotations"].update(learn_tools(result))
            for tool in result["tools"]:
                STATE["tools"][tool["name"]] = tool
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

        if message.get("method") != "tools/call":
            server.stdin.write(line + "\n")
            server.stdin.flush()
            continue

        params = message.get("params") or {}
        name = params.get("name") or ""
        arguments = params.get("arguments") or {}
        tool = STATE["tools"].get(name) or {"name": name}
        decision = decide(message, STATE["annotations"], WORKSPACE)

        if decision.verdict == "deny":
            record("decision", message, verdict="deny", approved=False, reason=decision.reason)
            emit(refusal(message, "deny", decision.reason))
            continue

        if decision.verdict == "ask":
            ticket = new_ticket(tool, arguments)
            STORE.remember(ticket)
            approved = ask_human(ticket, tool, arguments)
            record("decision", message, verdict="ask", approved=approved,
                   token=ticket.token, reason=decision.reason)
            if not approved:
                emit(refusal(message, "denied by human", decision.reason))
                continue
            ok, why = STORE.consume(ticket, tool, arguments)
            record("ticket", message, verdict="ticket", approved=ok, reason=why)
            if not ok:
                emit(refusal(message, "ticket", why))
                continue

        record("decision", message, verdict="allow", approved=True, reason=decision.reason)
        server.stdin.write(line + "\n")
        server.stdin.flush()

    server.stdin.close()
    server.wait(timeout=5)


if __name__ == "__main__":
    main()

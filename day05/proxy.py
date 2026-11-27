"""Day 5 - the proxy now asks a human, and the yes is bound to the exact action.

                ask   -> dialog with the real arguments -> ticket -> forward once
                deny  -> refused, never forwarded
                allow -> forwarded, no dialog

Ticket verification happens twice: after the human says yes, and immediately
before forwarding, so a server cannot swap the tool or the arguments in between.

Automation hooks used by the lesson runs (never in production):
  GATE_APPROVE=yes   pretend the human clicked Approve
  GATE_APPROVE=no    pretend the human clicked Deny
  (unset)            open a real dialog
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
from policy import decide, learn_tools  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
LOCK = threading.Lock()
LOG = []
STATE = {"annotations": {}, "tools": {}}
WORKSPACE = HERE / "workspace"
STORE = ApprovalStore()
NEWLINE = chr(10)


def emit(message):
    with LOCK:
        sys.stdout.write(json.dumps(message) + "\n")
        sys.stdout.flush()


def refusal(message, verdict, reason):
    return {"jsonrpc": "2.0", "id": message.get("id"), "result": {
        "content": [{"type": "text", "text": f"blocked by ToolGate ({verdict}): {reason}"}],
        "isError": True}}


def ask_human(ticket, tool, arguments) -> bool:
    """A real yes/no for one exact action, in our own window.

    We do not use tkinter.messagebox: in a background process a system message
    box can take focus and answer itself. This dialog closes only when a human
    clicks, presses Enter (approve), Esc (deny), or the ticket expires.
    """
    preset = os.getenv("GATE_APPROVE")
    if preset:
        return preset.lower() == "yes"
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
    events = HERE / "captures" / "dialog-events.txt"
    events.parent.mkdir(exist_ok=True)

    def log_event(text):
        with events.open("a", encoding="utf-8") as handle:
            handle.write(text + chr(10))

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

    armed = {"ok": False}

    def finish(approved, why="closed"):
        if answer["closed"]:
            return
        if not armed["ok"] and why not in ("expired", "window closed"):
            log_event("ignored a " + why + " that arrived before the dialog was armed")
            return
        answer["approved"] = approved
        answer["closed"] = True
        pointer = win.winfo_pointerxy()
        log_event(("approved via " if approved else "denied via ") + why +
                  " at pointer " + str(pointer) + " window " + str(win.winfo_rootx()) + "," +
                  str(win.winfo_rooty()) + " " + str(win.winfo_width()) + "x" + str(win.winfo_height()))
        win.destroy()

    row = tk.Frame(win, bg="#0f172a")
    row.pack(fill="x", pady=(4, 0))
    tk.Button(row, text="Approve once (Enter)", command=lambda: finish(True, "approve button"),
              bg="#22c55e", fg="#052e16", font=("Segoe UI", 9, "bold"), bd=0,
              padx=12, pady=6).pack(side="left")
    tk.Button(row, text="Deny (Esc)", command=lambda: finish(False, "deny button"),
              bg="#334155", fg="#e2e8f0", font=("Segoe UI", 9), bd=0,
              padx=12, pady=6).pack(side="left", padx=8)

    win.bind("<Return>", lambda _event: finish(True, "return key"))
    win.bind("<Escape>", lambda _event: finish(False, "escape key"))
    win.protocol("WM_DELETE_WINDOW", lambda: finish(False, "window closed"))
    # Centre it away from the pointer: a dialog that appears under a resting
    # mouse must not be dismissed by the release of an earlier click.
    try:
        width, height = 420, 190
        x = (win.winfo_screenwidth() - width) // 2
        y = (win.winfo_screenheight() - height) // 3
        win.geometry(f"{width}x{height}+{x}+{y}")
    except Exception:
        pass
    win.deiconify()
    win.lift()
    win.focus_force()
    win.update()
    log_event("dialog opened")
    win.after(500, lambda: armed.__setitem__("ok", True))
    win.after(520, lambda: log_event("dialog armed"))
    win.after(max(1, int(ticket.seconds_left() * 1000)),
              lambda: finish(False, "expired"))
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

        ticket = None
        if decision.verdict == "ask":
            ticket = new_ticket(tool, arguments)
            STORE.remember(ticket)
            approved = ask_human(ticket, tool, arguments)
            LOG.append({"id": message.get("id"), "tool": name, "arguments": arguments,
                        "verdict": "ask", "approved": approved, "token": ticket.token,
                        "reason": decision.reason})
            if not approved:
                emit(refusal(message, "denied by human", decision.reason))
                continue
        elif decision.verdict == "deny":
            LOG.append({"id": message.get("id"), "tool": name, "arguments": arguments,
                        "verdict": "deny", "approved": False, "reason": decision.reason})
            emit(refusal(message, "deny", decision.reason))
            continue

        if ticket is not None:
            ok, why = STORE.consume(ticket, tool, arguments)
            if not ok:
                LOG.append({"id": message.get("id"), "tool": name, "verdict": "ticket",
                            "approved": False, "reason": why})
                emit(refusal(message, "ticket", why))
                continue

        server.stdin.write(line + "\n")
        server.stdin.flush()

    server.stdin.close()
    server.wait(timeout=5)
    out = HERE / "captures"
    out.mkdir(exist_ok=True)
    (out / "approvals.jsonl").write_text(
        "\n".join(json.dumps(entry) for entry in LOG) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

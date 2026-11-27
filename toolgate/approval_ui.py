"""The approval dialog, shared by the stdio proxy and the HTTP gate."""

from __future__ import annotations

import json
import os

from .confirm import suffix_ok

NEWLINE = chr(10)


def ask_human(ticket, tool, arguments) -> bool:
    """A yes/no for one exact action. Automation hooks exist for tests:

    GATE_APPROVE=yes|no   pretend the answer
    GATE_TYPED=<text>     pretend this was typed into the code field
    """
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

    # A wrong code gets three tries. More than that is automation, not a person.
    attempts = {"left": 3}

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
            return
        attempts["left"] -= 1
        entry.delete(0, "end")
        if attempts["left"] <= 0:
            status.config(text="Too many wrong codes. This request is denied.")
            finish(False)
        else:
            status.config(text=f"That code does not match. {attempts['left']} tries left.")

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

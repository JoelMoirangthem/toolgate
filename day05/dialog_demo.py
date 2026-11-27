"""Shows the real approval dialog once and records the answer.

Used by the lesson to prove the dialog waits for a human:
    python dialog_demo.py
It writes captures/dialog-result.txt with approved=True/False.
"""

from __future__ import annotations

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from approval import new_ticket  # noqa: E402
from proxy import ask_human  # noqa: E402

TOOL = {
    "name": "delete_file",
    "description": "Delete one file inside the sandbox directory.",
    "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}},
}

ticket = new_ticket(TOOL, {"path": "notes/old.txt"})
approved = ask_human(ticket, TOOL, {"path": "notes/old.txt"})
out = pathlib.Path(__file__).resolve().parent / "captures"
out.mkdir(exist_ok=True)
(out / "dialog-result.txt").write_text(json.dumps({"approved": approved, "token": ticket.token}),
                                       encoding="utf-8")
print("approved:", approved)

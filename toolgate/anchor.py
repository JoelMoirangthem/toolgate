"""Anchors: prove that the last entries of the audit log were not deleted.

A hash chain detects edits and reordering inside the file. It cannot notice that
someone removed the final lines, because the remaining lines still verify. An
anchor is a short note, copied somewhere else, that remembers how many entries
existed and what the last hash was:

    toolgate anchor --audit captures/audit.jsonl --out anchors/today.json

The anchor is only useful if it lives somewhere the log's writer cannot change:
another disk, a ticket system, an email to yourself, a colleague's machine.

Set GATE_ANCHOR_KEY to sign the anchor with HMAC-SHA256. When a key is used, a
missing signature is a failure, not a reason to skip the check.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import pathlib
import time

from .audit import GENESIS
from .hashing import canonical

SIGNED_FIELDS = ("audit", "count", "head")


def read_head(audit_path):
    """(count, hash) of the last entry, or (0, GENESIS) for an empty log."""
    path = pathlib.Path(audit_path)
    if not path.exists():
        return 0, GENESIS
    last = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            last = json.loads(line)
    if not isinstance(last, dict):
        return 0, GENESIS
    return int(last.get("seq") or 0), str(last.get("hash") or GENESIS)


def _payload(record) -> str:
    return canonical({name: record.get(name) for name in SIGNED_FIELDS})


def sign(payload: str, key):
    if not key:
        return None
    return hmac.new(key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def make_anchor(audit_path, anchor_path, key=None):
    count, head = read_head(audit_path)
    record = {"audit": str(audit_path), "count": count, "head": head,
              "time": round(time.time(), 3)}
    record["signature"] = sign(_payload(record), key)
    path = pathlib.Path(anchor_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return record


def check(audit_path, anchor_path, key=None):
    """(ok, reason). Distinguishes truncation from a rewritten tail."""
    anchor_file = pathlib.Path(anchor_path)
    if not anchor_file.exists():
        return False, "anchor file is missing"
    try:
        record = json.loads(anchor_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False, "anchor file is not valid JSON"
    if not isinstance(record, dict):
        return False, "anchor file does not contain an object"

    if key:
        if not record.get("signature"):
            return False, "anchor is unsigned but a signing key was supplied"
        if not hmac.compare_digest(str(record["signature"]), str(sign(_payload(record), key))):
            return False, "anchor signature is wrong (anchor was edited, or the key changed)"
    elif record.get("signature"):
        return False, "anchor is signed; set GATE_ANCHOR_KEY to verify it"

    count, head = read_head(audit_path)
    try:
        anchored = int(record.get("count") or 0)
    except (TypeError, ValueError):
        return False, "anchor count is not a number"
    if count < anchored:
        return False, f"log is shorter than the anchor ({count} < {anchored}): entries were deleted"
    if count == anchored and head != record.get("head"):
        return False, "log has the anchored length but a different head: the tail was rewritten"
    if count > anchored:
        return True, f"chain intact, {count - anchored} entries added after the anchor"
    return True, "chain intact and matches the anchor"

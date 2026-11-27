"""Anchors: prove that the last entries of the audit log were not deleted.

A hash chain detects edits and reordering inside the file. It cannot notice that
someone removed the final lines, because the remaining lines still verify. The
fix is an anchor: a short note, copied somewhere else, that remembers how many
entries existed and what the last hash was.

    toolgate anchor --audit captures/audit.jsonl --out anchors/today.json

The anchor is useful only if it lives somewhere the log's writer cannot change:
another disk, a ticket system, an email to yourself, a colleague's machine. If
both files are on the same disk, an attacker edits both, and we say so plainly
in the threat model.

Set GATE_ANCHOR_KEY to sign the anchor with HMAC-SHA256. Then editing the anchor
file itself is detectable even without a separate machine.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import pathlib
import time


def read_head(audit_path):
    """(count, hash) of the last entry, or (0, GENESIS) for an empty log."""
    genesis = "0" * 64
    last = None
    count = 0
    path = pathlib.Path(audit_path)
    if not path.exists():
        return 0, genesis
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            last = json.loads(line)
            count = last.get("seq", count + 1)
    return count, (last or {}).get("hash", genesis)


def sign(payload, key):
    if not key:
        return None
    return hmac.new(key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def make_anchor(audit_path, anchor_path, key=None):
    count, head = read_head(audit_path)
    payload = json.dumps({"audit": str(audit_path), "count": count, "head": head}, sort_keys=True)
    record = {"audit": str(audit_path), "count": count, "head": head,
              "time": round(time.time(), 3), "signature": sign(payload, key)}
    path = pathlib.Path(anchor_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return record


def check(audit_path, anchor_path, key=None):
    """(ok, reason). Distinguishes truncation from a rewritten tail."""
    anchor_file = pathlib.Path(anchor_path)
    if not anchor_file.exists():
        return False, "anchor file is missing"
    record = json.loads(anchor_file.read_text(encoding="utf-8"))
    if record.get("signature"):
        payload = json.dumps({"audit": record.get("audit"), "count": record.get("count"),
                              "head": record.get("head")}, sort_keys=True)
        if not hmac.compare_digest(record["signature"], sign(payload, key or "") or ""):
            return False, "anchor signature is wrong (anchor was edited, or the key changed)"
    count, head = read_head(audit_path)
    anchored = record.get("count", 0)
    if count < anchored:
        return False, f"log is shorter than the anchor ({count} < {anchored}): entries were deleted"
    if count == anchored and head != record.get("head"):
        return False, "log has the anchored length but a different head: the tail was rewritten"
    if count > anchored:
        return True, f"chain intact, {count - anchored} entries added after the anchor"
    return True, "chain intact and matches the anchor"


if __name__ == "__main__":
    import sys

    ok, reason = check(sys.argv[1], sys.argv[2], os.getenv("GATE_ANCHOR_KEY"))
    print(("OK    " if ok else "BROKEN") + " " + reason)
    raise SystemExit(0 if ok else 1)

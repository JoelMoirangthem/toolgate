"""Day 6 - an audit log that shows when someone edits it.

Each line carries the hash of the line before it, so every entry seals the whole
history behind it:

    {"seq":1,"prev":"000...","event":"decision", ... ,"hash":"a1b2..."}
    {"seq":2,"prev":"a1b2...","event":"decision", ... ,"hash":"c3d4..."}

Change one field in the middle and every later line no longer matches. That is
detectable without any server, database or signature.

Honest limit: a chain catches edits and reordering, not the removal of the last
few lines. Proving "nothing was removed" needs an anchor outside the file (a
periodic hash to another system, a signature, or a notary). We note it here so
the threat model is not a fantasy.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import time

GENESIS = "0" * 64


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def entry_hash(previous: str, body: dict) -> str:
    """The seal over this entry, given the seal of the one before it."""
    return digest(previous + "\n" + canonical(body))


class AuditLog:
    def __init__(self, path):
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.previous = GENESIS
        self.count = 0
        if self.path.exists():
            self._resume()

    def _resume(self):
        last = None
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                last = json.loads(line)
        if last:
            self.previous = last["hash"]
            self.count = last["seq"]

    def append(self, event: str, **fields) -> dict:
        self.count += 1
        body = {"seq": self.count, "prev": self.previous, "time": round(time.time(), 3),
                "event": event, **fields}
        body["hash"] = entry_hash(self.previous, body)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(body, ensure_ascii=False) + "\n")
        self.previous = body["hash"]
        return body


def verify(path):
    """Return (ok, reason, seq). The first broken entry is named."""
    previous = GENESIS
    expected_seq = 1
    for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            return False, "line is not valid JSON", expected_seq
        if record.get("seq") != expected_seq:
            return False, "entries were removed or reordered", expected_seq
        if record.get("prev") != previous:
            return False, "chain link broken (entry inserted or removed)", expected_seq
        supplied = record.pop("hash", None)
        if entry_hash(previous, record) != supplied:
            return False, "entry was edited after it was written", expected_seq
        previous = supplied
        expected_seq += 1
    return True, "chain intact", None


if __name__ == "__main__":
    import sys

    target = sys.argv[1] if len(sys.argv) > 1 else "captures/audit.jsonl"
    ok, reason, seq = verify(target)
    print("OK   ", target, "-", reason) if ok else print("BROKEN", target, "-", reason, "at entry", seq)
    raise SystemExit(0 if ok else 1)

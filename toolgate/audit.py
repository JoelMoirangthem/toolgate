"""A tamper-evident audit log.

Each line carries the hash of the line before it, so every entry seals the whole
history behind it:

    {"seq":1,"prev":"000...","event":"decision", ... ,"hash":"a1b2..."}
    {"seq":2,"prev":"a1b2...","event":"decision", ... ,"hash":"c3d4..."}

Edit a field in the middle and verification names that entry. Remove or reorder
entries and it notices too.

Honest limit: a chain cannot notice that the *last* lines were deleted, because
what remains still verifies. `toolgate anchor` exists for exactly that, and the
anchor is only useful if it is stored somewhere else.
"""

from __future__ import annotations

import json
import pathlib
import time

from .hashing import canonical, chain_hash, digest

GENESIS = "0" * 64


def entry_hash(previous: str, body: dict) -> str:
    return chain_hash(previous, body)


class ChainBroken(RuntimeError):
    """Raised when appending to a log whose chain no longer verifies."""


class AuditLog:
    def __init__(self, path):
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.previous = GENESIS
        self.count = 0
        if self.path.exists() and self.path.stat().st_size:
            ok, reason, seq = verify(self.path)
            if not ok:
                raise ChainBroken(f"refusing to append to a broken chain: {reason} at entry {seq}")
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
        if not isinstance(record, dict):
            return False, "entry is not a JSON object", expected_seq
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


__all__ = ["AuditLog", "ChainBroken", "GENESIS", "canonical", "digest", "entry_hash", "verify"]

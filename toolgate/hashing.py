"""One definition of canonical JSON and hashing, shared by every module.

Two copies of `canonical` had already drifted once; a single implementation
means an approval digest and an audit hash can never disagree about spacing.
"""

from __future__ import annotations

import hashlib
import json


def canonical(value) -> str:
    """One string for any value, independent of key order or spacing."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def chain_hash(previous: str, body: dict) -> str:
    """The seal over one entry, given the seal of the entry before it."""
    return digest(previous + "\n" + canonical(body))

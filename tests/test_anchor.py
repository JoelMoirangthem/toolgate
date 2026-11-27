"""Anchor tests: truncation and tail rewriting must be detectable."""

from __future__ import annotations

import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from toolgate.anchor import check, make_anchor  # noqa: E402
from toolgate.audit import AuditLog  # noqa: E402


def build(path, count=4):
    log = AuditLog(path)
    for index in range(count):
        log.append("decision", tool="delete_file", arguments={"path": f"f{index}.txt"},
                   verdict="ask", approved=True)
    return log


def test_anchor_matches_an_untouched_log(tmp_path):
    audit = tmp_path / "audit.jsonl"
    anchor = tmp_path / "anchor.json"
    build(audit)
    make_anchor(audit, anchor)
    ok, reason = check(audit, anchor)
    assert ok and "matches the anchor" in reason


def test_truncated_log_is_caught(tmp_path):
    audit = tmp_path / "audit.jsonl"
    anchor = tmp_path / "anchor.json"
    build(audit, 4)
    make_anchor(audit, anchor)
    lines = audit.read_text(encoding="utf-8").splitlines()
    audit.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
    ok, reason = check(audit, anchor)
    assert not ok and "entries were deleted" in reason


def test_tail_edit_without_rehash_is_caught_by_the_chain(tmp_path):
    from toolgate.audit import verify

    audit = tmp_path / "audit.jsonl"
    build(audit, 3)
    lines = audit.read_text(encoding="utf-8").splitlines()
    record = json.loads(lines[-1])
    record["approved"] = False
    lines[-1] = json.dumps(record)
    audit.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ok, reason, seq = verify(audit)
    assert not ok and seq == 3 and "edited" in reason


def test_tail_rewrite_with_a_recomputed_hash_is_caught_by_the_anchor(tmp_path):
    from toolgate.audit import entry_hash

    audit = tmp_path / "audit.jsonl"
    anchor = tmp_path / "anchor.json"
    build(audit, 3)
    make_anchor(audit, anchor)
    lines = audit.read_text(encoding="utf-8").splitlines()
    record = json.loads(lines[-1])
    record["approved"] = False
    body = {key: value for key, value in record.items() if key != "hash"}
    record["hash"] = entry_hash(record["prev"], body)      # a careful attacker
    lines[-1] = json.dumps(record)
    audit.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ok, reason = check(audit, anchor)
    assert not ok and "tail was rewritten" in reason


def test_new_entries_after_an_anchor_are_fine(tmp_path):
    audit = tmp_path / "audit.jsonl"
    anchor = tmp_path / "anchor.json"
    log = build(audit, 2)
    make_anchor(audit, anchor)
    log.append("decision", tool="echo", arguments={"text": "hi"}, verdict="allow", approved=True)
    ok, reason = check(audit, anchor)
    assert ok and "1 entries added after the anchor" in reason


def test_signed_anchor_detects_tampering(tmp_path, monkeypatch):
    audit = tmp_path / "audit.jsonl"
    anchor = tmp_path / "anchor.json"
    monkeypatch.setenv("GATE_ANCHOR_KEY", "local-demo-key")
    build(audit, 3)
    make_anchor(audit, anchor, key=os.environ["GATE_ANCHOR_KEY"])
    record = json.loads(anchor.read_text(encoding="utf-8"))
    record["count"] = 1                      # try to hide the last two entries
    anchor.write_text(json.dumps(record), encoding="utf-8")
    ok, reason = check(audit, anchor, key=os.environ["GATE_ANCHOR_KEY"])
    assert not ok and "signature is wrong" in reason


def test_missing_anchor_is_reported(tmp_path):
    audit = tmp_path / "audit.jsonl"
    build(audit)
    ok, reason = check(audit, tmp_path / "nope.json")
    assert not ok and "missing" in reason


def test_signed_anchor_requires_the_key(tmp_path):
    audit = tmp_path / "audit.jsonl"
    anchor = tmp_path / "anchor.json"
    build(audit)
    make_anchor(audit, anchor, key="secret")
    ok, reason = check(audit, anchor, key=None)
    assert not ok and "signed; set GATE_ANCHOR_KEY" in reason


def test_unsigned_anchor_is_rejected_when_a_key_is_supplied(tmp_path):
    audit = tmp_path / "audit.jsonl"
    anchor = tmp_path / "anchor.json"
    build(audit)
    make_anchor(audit, anchor)
    ok, reason = check(audit, anchor, key="secret")
    assert not ok and "unsigned" in reason


def test_invalid_anchor_json_is_reported_not_raised(tmp_path):
    audit = tmp_path / "audit.jsonl"
    anchor = tmp_path / "anchor.json"
    build(audit)
    anchor.write_text("{not json", encoding="utf-8")
    ok, reason = check(audit, anchor)
    assert not ok and "not valid JSON" in reason


def test_non_numeric_anchor_count_is_reported(tmp_path):
    audit = tmp_path / "audit.jsonl"
    anchor = tmp_path / "anchor.json"
    build(audit)
    make_anchor(audit, anchor)
    record = json.loads(anchor.read_text(encoding="utf-8"))
    record["count"] = "many"
    anchor.write_text(json.dumps(record), encoding="utf-8")
    ok, reason = check(audit, anchor)
    assert not ok and "not a number" in reason

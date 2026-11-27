"""Day 6 tests: the log must notice edits, and the confirmation must resist clicks."""

from __future__ import annotations

import json

import pytest


from toolgate.audit import AuditLog, verify
from toolgate.confirm import suffix_ok


def build(path, count=3):
    log = AuditLog(path)
    for index in range(count):
        log.append("decision", tool="delete_file", arguments={"path": f"f{index}.txt"},
                   verdict="ask", approved=True)
    return log


def test_clean_chain_verifies(tmp_path):
    path = tmp_path / "audit.jsonl"
    build(path)
    ok, reason, seq = verify(path)
    assert ok and reason == "chain intact" and seq is None


def test_edited_entry_is_caught(tmp_path):
    path = tmp_path / "audit.jsonl"
    build(path)
    lines = path.read_text(encoding="utf-8").splitlines()
    record = json.loads(lines[1])
    record["approved"] = False          # pretend the delete was refused
    lines[1] = json.dumps(record)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ok, reason, seq = verify(path)
    assert not ok and seq == 2 and "edited" in reason


def test_removed_entry_is_caught(tmp_path):
    path = tmp_path / "audit.jsonl"
    build(path)
    lines = path.read_text(encoding="utf-8").splitlines()
    del lines[1]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ok, reason, seq = verify(path)
    assert not ok and "removed or reordered" in reason


def test_reordered_entries_are_caught(tmp_path):
    path = tmp_path / "audit.jsonl"
    build(path)
    lines = path.read_text(encoding="utf-8").splitlines()
    lines[1], lines[2] = lines[2], lines[1]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ok, reason, _ = verify(path)
    assert not ok


def test_resume_keeps_the_chain_valid(tmp_path):
    path = tmp_path / "audit.jsonl"
    build(path, count=2)
    reopened = AuditLog(path)
    reopened.append("decision", tool="echo", arguments={"text": "hi"}, verdict="allow", approved=True)
    ok, reason, _ = verify(path)
    assert ok, reason


def test_correct_suffix_is_accepted():
    assert suffix_ok("520c", "8a7bbd67aae9520c")


def test_wrong_suffix_is_rejected():
    assert not suffix_ok("0000", "8a7bbd67aae9520c")


def test_empty_confirmation_is_rejected():
    assert not suffix_ok("", "8a7bbd67aae9520c")
    assert not suffix_ok("   ", "8a7bbd67aae9520c")


def test_suffix_is_case_and_space_insensitive():
    assert suffix_ok(" 52 0C ", "8a7bbd67aae9520c")


def test_whole_token_is_accepted_for_short_tokens():
    assert suffix_ok("abcd", "abcd", length=8)


def test_appending_to_a_broken_chain_is_refused(tmp_path):
    from toolgate.audit import ChainBroken, AuditLog

    path = tmp_path / "audit.jsonl"
    build(path)
    lines = path.read_text(encoding="utf-8").splitlines()
    record = json.loads(lines[1])
    record["approved"] = False
    lines[1] = json.dumps(record)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(ChainBroken):
        AuditLog(path)

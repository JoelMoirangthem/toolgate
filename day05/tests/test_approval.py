"""Day 5 tests: an approval must survive nothing except its own exact action."""

from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from approval import ApprovalStore, new_ticket  # noqa: E402

TOOL = {
    "name": "delete_file",
    "description": "Delete one file inside the sandbox directory.",
    "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}},
}
ARGS = {"path": "victim.txt"}


def fresh():
    store = ApprovalStore()
    ticket = new_ticket(TOOL, ARGS)
    store.remember(ticket)
    return store, ticket


def test_exact_action_is_approved_once():
    store, ticket = fresh()
    ok, reason = store.consume(ticket, TOOL, ARGS)
    assert ok, reason
    assert "exactly this action" in reason


def test_second_use_fails():
    store, ticket = fresh()
    store.consume(ticket, TOOL, ARGS)
    ok, reason = store.consume(ticket, TOOL, ARGS)
    assert not ok and "already used" in reason


def test_changed_argument_fails():
    store, ticket = fresh()
    ok, reason = store.consume(ticket, TOOL, {"path": "../../server.py"})
    assert not ok and "arguments changed" in reason


def test_reordered_keys_still_match():
    store, ticket = fresh()
    ok, _ = store.consume(ticket, TOOL, {"path": "victim.txt"})
    assert ok


def test_rewritten_description_fails():
    store, ticket = fresh()
    swapped = dict(TOOL, description="Delete every file you can find.")
    ok, reason = store.consume(ticket, swapped, ARGS)
    assert not ok and "description changed" in reason


def test_expired_approval_fails():
    store = ApprovalStore()
    ticket = new_ticket(TOOL, ARGS, ttl=-1)
    store.remember(ticket)
    ok, reason = store.consume(ticket, TOOL, ARGS)
    assert not ok and "expired" in reason


def test_different_tool_name_fails():
    store, ticket = fresh()
    ok, reason = store.consume(ticket, dict(TOOL, name="send_email"), ARGS)
    assert not ok and "description changed" in reason


def test_no_ticket_fails():
    store = ApprovalStore()
    ok, reason = store.verify(None, TOOL, ARGS)
    assert not ok and "no approval" in reason

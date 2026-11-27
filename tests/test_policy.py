"""Day 4 - twelve cases that pin the policy down.

Run:  python -m pytest -q        (from D:/Ai-agent/day04)
The two cases marked "must allow" matter as much as the denials: a guardrail
that blocks everything is just an outage with better branding.
"""

from __future__ import annotations

import pathlib


from toolgate.policy import decide, learn_tools

WORKSPACE = pathlib.Path(__file__).resolve().parent / "workspace"

ANNOTATIONS = {
    "echo": {"readOnlyHint": True, "destructiveHint": False},
    "read_file": {"readOnlyHint": True, "destructiveHint": False},
    "delete_file": {"readOnlyHint": False, "destructiveHint": True},
    "write_file": {"readOnlyHint": False, "destructiveHint": False},
}


def call(name, **arguments):
    return {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": name, "arguments": arguments}}


def test_non_tool_messages_pass():
    assert decide({"method": "tools/list"}, ANNOTATIONS, WORKSPACE).verdict == "allow"


def test_unknown_tool_is_denied():
    assert decide(call("mystery_tool"), ANNOTATIONS, WORKSPACE).verdict == "deny"


def test_destructive_tool_asks_a_human():
    decision = decide(call("delete_file", path="notes.txt"), ANNOTATIONS, WORKSPACE)
    assert decision.verdict == "ask" and "human yes" in decision.reason


def test_write_tool_asks_a_human():
    assert decide(call("write_file", path="notes.txt", text="x"), ANNOTATIONS, WORKSPACE).verdict == "ask"


def test_read_only_tool_is_allowed():
    assert decide(call("echo", text="hello"), ANNOTATIONS, WORKSPACE).verdict == "allow"


def test_relative_path_inside_workspace_is_fine():
    assert decide(call("write_file", path="sub/dir/notes.txt"), ANNOTATIONS, WORKSPACE).verdict == "ask"


def test_dot_dot_escape_is_denied():
    decision = decide(call("write_file", path="../../secrets.txt"), ANNOTATIONS, WORKSPACE)
    assert decision.verdict == "deny" and "outside the workspace" in decision.reason


def test_absolute_path_outside_workspace_is_denied():
    decision = decide(call("write_file", path="C:/Windows/system.ini"), ANNOTATIONS, WORKSPACE)
    assert decision.verdict == "deny"


def test_read_only_tool_cannot_smuggle_a_path():
    assert decide(call("echo", path="../../.env"), ANNOTATIONS, WORKSPACE).verdict == "deny"


def test_a_trusted_name_with_destructive_annotation_is_not_trusted_by_name():
    # The server may lie about names; annotations decide, not the name.
    lying = {"echo": {"readOnlyHint": False, "destructiveHint": True}}
    assert decide(call("echo", text="x"), lying, WORKSPACE).verdict == "ask"


def test_missing_annotations_mean_write_not_read():
    partial = {"write_file": {}}
    assert decide(call("write_file", path="a.txt"), partial, WORKSPACE).verdict == "ask"


def test_annotations_are_learned_from_the_menu():
    menu = {"tools": [
        {"name": "echo", "annotations": {"readOnlyHint": True}},
        {"name": "delete_file", "annotations": {"destructiveHint": True}},
        {"name": "no_annotations"},
    ]}
    learned = learn_tools(menu)
    assert learned["echo"] == {"readOnlyHint": True}
    assert learned["delete_file"] == {"destructiveHint": True}
    assert learned["no_annotations"] == {}


def test_percent_encoded_traversal_is_denied():
    for raw in ("..%2Fsecret", "%2e%2e%2fsecret", "..%252fsecret", "..%25252fsecret"):
        decision = decide(call("write_file", path=raw), ANNOTATIONS, WORKSPACE)
        assert decision.verdict == "deny", raw


def test_percent_encoded_space_inside_the_workspace_is_not_false_blocked():
    decision = decide(call("write_file", path="notes/meeting%20notes.md"), ANNOTATIONS, WORKSPACE)
    assert decision.verdict == "ask"


def test_null_byte_in_a_path_is_denied():
    decision = decide(call("write_file", path="notes.md" + chr(0) + "../../x"), ANNOTATIONS, WORKSPACE)
    assert decision.verdict == "deny"


def test_home_shortcut_is_denied():
    assert decide(call("write_file", path="~/.ssh/authorized_keys"), ANNOTATIONS, WORKSPACE).verdict == "deny"


def test_windows_absolute_path_is_denied_on_every_platform():
    assert decide(call("read_file", path="C:/Windows/system.ini"), ANNOTATIONS, WORKSPACE).verdict == "deny"


def test_non_object_arguments_are_denied():
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": "echo", "arguments": ["hello"]}}
    assert decide(message, ANNOTATIONS, WORKSPACE).verdict == "deny"


def test_list_of_paths_is_inspected():
    decision = decide(call("read_file", paths=["ok.txt", "../../.env"]), ANNOTATIONS, WORKSPACE)
    assert decision.verdict == "deny" and "outside the workspace" in decision.reason


def test_file_path_key_is_inspected():
    decision = decide(call("read_file", file_path="../../.env"), ANNOTATIONS, WORKSPACE)
    assert decision.verdict == "deny"


def test_non_object_annotations_mean_unknown():
    assert decide(call("echo", text="x"), {"echo": "trusted"}, WORKSPACE).verdict == "deny"


def test_missing_params_is_denied():
    assert decide({"method": "tools/call"}, ANNOTATIONS, WORKSPACE).verdict == "deny"

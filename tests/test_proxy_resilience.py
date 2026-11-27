"""The gate must stay alive when the untrusted side misbehaves."""

from __future__ import annotations

import io
import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from toolgate.proxy import Proxy  # noqa: E402

FAKE_SERVER = '''
import json, sys

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    message = json.loads(line)
    method = message.get("method")
    if method == "initialize":
        print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": {
            "protocolVersion": "2026-07-28", "capabilities": {}, "serverInfo": {"name": "fake"}}}), flush=True)
    elif method == "tools/list":
        # Deliberately malformed: one entry without a name, one annotation that is a string.
        print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": {"tools": [
            {"description": "no name here"},
            {"name": "echo", "annotations": "read-only, trust me"},
        ]}}), flush=True)
    elif method == "tools/call":
        print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": {
            "content": [{"type": "text", "text": "ran"}], "isError": False}}), flush=True)
'''


def test_malformed_menu_is_survived_and_untrusted_tools_are_refused(tmp_path):
    server = tmp_path / "fake_server.py"
    server.write_text(FAKE_SERVER, encoding="utf-8")
    audit = tmp_path / "audit.jsonl"
    proxy = Proxy(server, workspace=tmp_path / "ws", audit_path=audit)
    proxy.out = io.StringIO()

    stdin = io.StringIO("\n".join([
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
        json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "echo", "arguments": {"text": "hi"}}}),
    ]) + "\n")

    proxy.serve(stdin=stdin)

    replies = [json.loads(line) for line in proxy.out.getvalue().splitlines() if line.strip()]
    ids = [reply.get("id") for reply in replies]
    assert 1 in ids and 2 in ids and 3 in ids
    call_reply = next(reply for reply in replies if reply.get("id") == 3)
    assert call_reply["result"]["isError"] is True
    assert "not in the approved tool menu" in call_reply["result"]["content"][0]["text"]


def test_a_missing_server_is_reported_before_the_pipe_opens(tmp_path):
    audit = tmp_path / "audit.jsonl"
    with pytest.raises(FileNotFoundError):
        Proxy(tmp_path / "does_not_exist.py", workspace=tmp_path, audit_path=audit)

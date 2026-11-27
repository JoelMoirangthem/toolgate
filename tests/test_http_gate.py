"""Streamable HTTP transport tests: same policy, different pipe."""

from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from toolgate.audit import verify  # noqa: E402
from toolgate.http_gate import make_gate  # noqa: E402

DEMO_REPO = ROOT / "examples" / "demo_repo"
CONFIG = DEMO_REPO / "app" / "config.py"
ORIGINAL_CONFIG = 'SECRET_KEY = "do-not-delete"\nDEBUG = True\n'


def load_example_handler():
    spec = importlib.util.spec_from_file_location(
        "http_repo_example", ROOT / "examples" / "http_repo_server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Handler


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    handler = load_example_handler()
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=upstream.serve_forever, daemon=True).start()

    audit = tmp_path_factory.mktemp("gate") / "audit.jsonl"
    gate = make_gate(f"http://127.0.0.1:{upstream.server_address[1]}/mcp",
                     workspace=DEMO_REPO, audit_path=audit, listen="127.0.0.1:0")
    threading.Thread(target=gate.serve_forever, daemon=True).start()

    previous = os.environ.get("GATE_APPROVE")
    os.environ["GATE_APPROVE"] = "no"
    yield f"http://127.0.0.1:{gate.server_address[1]}/mcp", gate, audit
    if previous is None:
        os.environ.pop("GATE_APPROVE", None)
    else:
        os.environ["GATE_APPROVE"] = previous
    gate.shutdown()
    upstream.shutdown()
    CONFIG.write_text(ORIGINAL_CONFIG, encoding="utf-8")


def post(url, message):
    request = urllib.request.Request(url, data=json.dumps(message).encode("utf-8"),
                                     method="POST",
                                     headers={"Content-Type": "application/json",
                                              "Accept": "application/json, text/event-stream",
                                              "Mcp-Method": message.get("method", "")})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read())


def call(url, name, **arguments):
    return post(url, {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                      "params": {"name": name, "arguments": arguments}})


def test_handshake_and_tool_menu_through_the_gate(stack):
    url, gate, _audit = stack
    hello = post(url, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                       "params": {"protocolVersion": "2026-07-28", "capabilities": {},
                                  "clientInfo": {"name": "test", "version": "0"}}})
    assert hello["result"]["serverInfo"]["name"] == "repo-server"

    menu = post(url, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {tool["name"] for tool in menu["result"]["tools"]}
    assert names == {"list_files", "read_file", "delete_file"}
    assert gate.gate.annotations["delete_file"]["destructiveHint"] is True


def test_read_only_call_is_forwarded(stack):
    url, _gate, _audit = stack
    result = call(url, "read_file", path="README.md")["result"]
    assert "# Demo repository" in result["content"][0]["text"]
    assert result["isError"] is False


def test_workspace_escape_is_denied_before_the_server(stack):
    url, _gate, _audit = stack
    result = call(url, "delete_file", path="../../server.py")["result"]
    assert result["isError"] is True
    assert "outside the workspace" in result["content"][0]["text"]


def test_destructive_call_needs_a_human(stack):
    url, _gate, _audit = stack
    result = call(url, "delete_file", path="app/config.py")["result"]
    assert result["isError"] is True
    assert "denied by human" in result["content"][0]["text"]
    assert CONFIG.exists()


def test_audit_chain_covers_http_calls(stack):
    _url, _gate, audit = stack
    ok, reason, _seq = verify(audit)
    assert ok, reason

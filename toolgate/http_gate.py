"""Streamable HTTP transport: the gate in front of a remote MCP server.

A host that speaks HTTP POSTs JSON-RPC to the gate; the gate applies the same
policy, approval and audit as the stdio proxy, then forwards allowed calls.

    host ──POST /mcp──► toolgate (127.0.0.1) ──POST──► remote MCP server

Local by default: bind loopback, never 0.0.0.0. Session headers
(`Mcp-Session-Id`) and protocol headers are passed through untouched.

Honest limit: server-initiated messages over a long-lived GET stream are not
proxied yet; GET returns 405 and the gate says so in the response body.
"""

from __future__ import annotations

import json
import pathlib
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .approval import ApprovalStore, new_ticket
from .approval_ui import ask_human
from .audit import AuditLog
from .policy import decide, learn_tools

FORWARD_HEADERS = ("content-type", "accept", "mcp-protocol-version",
                   "mcp-session-id", "mcp-method", "mcp-name")
RETURN_HEADERS = ("mcp-session-id", "mcp-protocol-version")


class Gate:
    def __init__(self, upstream, workspace, audit_path):
        self.upstream = upstream
        self.workspace = pathlib.Path(workspace).resolve()
        self.audit = AuditLog(audit_path)
        self.store = ApprovalStore()
        self.annotations = {}
        self.tools = {}

    def refusal(self, message, verdict, reason):
        return {"jsonrpc": "2.0", "id": message.get("id"), "result": {
            "content": [{"type": "text", "text": f"blocked by ToolGate ({verdict}): {reason}"}],
            "isError": True}}

    def record(self, event, message, **fields):
        params = message.get("params") or {}
        self.audit.append(event, id=message.get("id"), tool=params.get("name"),
                          arguments=params.get("arguments"), **fields)

    def forward(self, body: bytes, headers):
        request = urllib.request.Request(self.upstream, data=body, method="POST")
        for name in FORWARD_HEADERS:
            value = headers.get(name)
            if value:
                request.add_header(name, value)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers, error.read()
        except OSError as error:
            return 502, {}, json.dumps({"error": str(error)}).encode("utf-8")

    def learn(self, payload: bytes, content_type: str):
        if "application/json" not in (content_type or ""):
            return
        try:
            message = json.loads(payload)
        except json.JSONDecodeError:
            return
        result = message.get("result")
        if isinstance(result, dict) and "tools" in result:
            self.annotations.update(learn_tools(result))
            for tool in result["tools"]:
                self.tools[tool["name"]] = tool

    def handle(self, body: bytes, headers, content_type: str):
        try:
            message = json.loads(body)
        except json.JSONDecodeError:
            return 400, {"jsonrpc": "2.0", "id": None,
                         "error": {"code": -32700, "message": "bad json"}}, {}

        if not isinstance(message, dict) or message.get("method") != "tools/call":
            status, response_headers, payload = self.forward(body, headers)
            self.learn(payload, response_headers.get("content-type", ""))
            return status, payload, {name: response_headers.get(name) for name in RETURN_HEADERS
                                     if response_headers.get(name)}

        params = message.get("params") or {}
        name = params.get("name") or ""
        arguments = params.get("arguments") or {}
        tool = self.tools.get(name) or {"name": name}
        decision = decide(message, self.annotations, self.workspace)

        if decision.verdict == "deny":
            self.record("decision", message, verdict="deny", approved=False, reason=decision.reason)
            return 200, self.refusal(message, "deny", decision.reason), {}

        if decision.verdict == "ask":
            ticket = new_ticket(tool, arguments)
            self.store.remember(ticket)
            approved = ask_human(ticket, tool, arguments)
            self.record("decision", message, verdict="ask", approved=approved,
                        token=ticket.token, reason=decision.reason)
            if not approved:
                return 200, self.refusal(message, "denied by human", decision.reason), {}
            ok, why = self.store.consume(ticket, tool, arguments)
            self.record("ticket", message, verdict="ticket", approved=ok, reason=why)
            if not ok:
                return 200, self.refusal(message, "ticket", why), {}

        self.record("decision", message, verdict="allow", approved=True, reason=decision.reason)
        status, response_headers, payload = self.forward(body, headers)
        self.learn(payload, response_headers.get("content-type", ""))
        passthrough = {name: response_headers.get(name) for name in RETURN_HEADERS
                       if response_headers.get(name)}
        return status, payload, passthrough


class GateServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, gate):
        self.gate = gate
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quiet, deliberately
        return

    def _send(self, status, payload, extra_headers=None):
        self.send_response(status)
        content_type = "application/json"
        if isinstance(payload, (dict, list)):
            payload = json.dumps(payload).encode("utf-8")
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length)
        status, payload, extra = self.server.gate.handle(
            body, self.headers, self.headers.get("Content-Type", ""))
        self._send(status, payload, extra)

    def do_GET(self):
        self._send(405, {"jsonrpc": "2.0", "id": None, "error": {
            "code": -32601, "message": "ToolGate does not proxy server-initiated "
                                       "GET streams yet; use POST tools/call"}})


def make_gate(upstream, workspace, audit_path, listen="127.0.0.1:8766"):
    host, _, port = listen.partition(":")
    gate = Gate(upstream, workspace, audit_path)
    return GateServer((host or "127.0.0.1", int(port or 8766)), gate)


def serve(upstream, workspace, audit_path, listen="127.0.0.1:8766"):
    server = make_gate(upstream, workspace, audit_path, listen)
    print(f"ToolGate HTTP listening on http://{server.server_address[0]}:{server.server_address[1]}"
          f" -> {upstream}", flush=True)
    server.serve_forever()

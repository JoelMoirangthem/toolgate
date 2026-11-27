"""Streamable HTTP transport: the gate in front of a remote MCP server.

    host ──POST /mcp──► toolgate (127.0.0.1) ──POST──► remote MCP server

The same policy, approval and audit as the stdio proxy. Loopback binding plus a
Host-header allowlist keeps DNS-rebinding pages from reaching the gate.

Honest limits:
  * server-initiated messages on a long-lived `GET` stream are not proxied (405);
  * JSON-RPC batches are rejected rather than inspected, because MCP does not use
    them and forwarding them would skip the policy entirely;
  * responses are buffered, so very large streamed responses are not supported.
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

FORWARD_HEADERS = ("accept", "content-type", "mcp-protocol-version",
                   "mcp-session-id", "mcp-method", "mcp-name")
RETURN_HEADERS = ("mcp-session-id", "mcp-protocol-version", "content-type")
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}
MAX_BODY = 8 * 1024 * 1024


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
        params = (message.get("params") if isinstance(message, dict) else None) or {}
        self.audit.append(event, id=message.get("id") if isinstance(message, dict) else None,
                          tool=params.get("name"), arguments=params.get("arguments"), **fields)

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
        except (OSError, ValueError) as error:
            return 502, {}, json.dumps({"error": str(error)}).encode("utf-8")

    def learn(self, payload: bytes, content_type: str):
        if "application/json" not in (content_type or ""):
            return
        try:
            message = json.loads(payload)
        except json.JSONDecodeError:
            return
        result = message.get("result") if isinstance(message, dict) else None
        if isinstance(result, dict) and "tools" in result:
            self.annotations.update(learn_tools(result))
            for tool in result["tools"] or []:
                if isinstance(tool, dict) and isinstance(tool.get("name"), str):
                    self.tools[tool["name"]] = tool

    def prefetch(self):
        """Ask the upstream for its menu ourselves.

        A host may call tools/call without ever listing tools, and a restarted
        gate must not depend on the client's behaviour to know what is safe.
        Best effort: if it fails, the gate still runs and denies the unknown.
        """
        headers = {"content-type": "application/json",
                   "accept": "application/json, text/event-stream",
                   "mcp-protocol-version": "2026-07-28"}
        try:
            _status, _headers, _payload = self.forward(
                json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                            "params": {"protocolVersion": "2026-07-28", "capabilities": {},
                                       "clientInfo": {"name": "toolgate", "version": "0.1.0"}}}).encode(),
                dict(headers, **{"mcp-method": "initialize"}))
            status, response_headers, payload = self.forward(
                json.dumps({"jsonrpc": "2.0", "id": 0, "method": "tools/list"}).encode(),
                dict(headers, **{"mcp-method": "tools/list"}))
            if status == 200:
                self.learn(payload, response_headers.get("content-type", ""))
        except Exception:
            return False
        return bool(self.tools)

    def passthrough_headers(self, response_headers):
        return {name: response_headers.get(name) for name in RETURN_HEADERS
                if response_headers.get(name)}

    def handle(self, body: bytes, headers, content_type: str):
        try:
            message = json.loads(body)
        except json.JSONDecodeError:
            return 400, {"jsonrpc": "2.0", "id": None,
                         "error": {"code": -32700, "message": "bad json"}}, {}
        if not isinstance(message, dict):
            # A batch would let a tools/call ride in uninspected. Refuse it.
            return 400, {"jsonrpc": "2.0", "id": None, "error": {
                "code": -32600, "message": "JSON-RPC batches are not supported by the gate"}}, {}

        if message.get("method") != "tools/call":
            status, response_headers, payload = self.forward(body, headers)
            self.learn(payload, response_headers.get("content-type", ""))
            return status, payload, self.passthrough_headers(response_headers)

        params = message.get("params") or {}
        name = params.get("name") if isinstance(params, dict) else ""
        arguments = (params.get("arguments") if isinstance(params, dict) else None) or {}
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
        return status, payload, self.passthrough_headers(response_headers)


class GateServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, gate):
        self.gate = gate
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quiet by design
        return

    # ---- helpers -------------------------------------------------------
    def host_allowed(self):
        host = (self.headers.get("Host") or "").split(":")[0].strip().lower()
        return host in LOCAL_HOSTS or host == ""

    def reject(self, status, message):
        payload = json.dumps({"jsonrpc": "2.0", "id": None,
                              "error": {"code": -32600, "message": message}}).encode("utf-8")
        self._send(status, payload, content_type="application/json")

    def _send(self, status, payload, extra_headers=None, content_type="application/json"):
        if isinstance(payload, (dict, list)):
            payload = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(payload)

    # ---- verbs ---------------------------------------------------------
    def do_POST(self):
        if not self.host_allowed():
            self.reject(403, "the gate only answers on loopback hosts")
            return
        if (self.headers.get("Transfer-Encoding") or "").lower() == "chunked":
            self.reject(411, "chunked requests are not supported; send Content-Length")
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            self.reject(413, f"request larger than {MAX_BODY} bytes")
            return
        body = self.rfile.read(length)
        try:
            status, payload, extra = self.server.gate.handle(
                body, self.headers, self.headers.get("Content-Type", ""))
        except Exception as error:  # keep serving; a crash here would open the gate
            self.reject(500, f"gate error: {error}")
            return
        self._send(status, payload, extra, content_type=extra.get("content-type", "application/json"))

    def do_GET(self):
        if not self.host_allowed():
            self.reject(403, "the gate only answers on loopback hosts")
            return
        self._send(405, {"jsonrpc": "2.0", "id": None, "error": {
            "code": -32601, "message": "ToolGate does not proxy server-initiated "
                                       "GET streams yet; use POST tools/call"}})


def _check_loopback(host):
    if host not in LOCAL_HOSTS:
        raise ValueError(f"refusing to bind {host!r}: the gate is loopback-only "
                         f"(use 127.0.0.1 or localhost)")


def make_gate(upstream, workspace, audit_path, listen="127.0.0.1:8766"):
    host, _, port = listen.partition(":")
    host = host or "127.0.0.1"
    _check_loopback(host)
    gate = Gate(upstream, workspace, audit_path)
    gate.prefetch()
    return GateServer((host, int(port or 8766)), gate)


def serve(upstream, workspace, audit_path, listen="127.0.0.1:8766"):
    server = make_gate(upstream, workspace, audit_path, listen)
    print(f"ToolGate HTTP listening on http://{server.server_address[0]}:{server.server_address[1]}"
          f" -> {upstream}", flush=True)
    server.serve_forever()

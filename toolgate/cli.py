"""Command line: run the gate, verify the log, anchor the head."""

from __future__ import annotations

import argparse
import os
import pathlib
import sys

from . import __version__, anchor as anchors
from .audit import ChainBroken, verify
from .proxy import Proxy


def _verify(args) -> int:
    audit = pathlib.Path(args.audit)
    if not audit.exists():
        print(f"BROKEN {audit} - file does not exist")
        return 1
    ok, reason, seq = verify(audit)
    print(("OK    " if ok else "BROKEN") + f" {audit} - {reason}" +
          (f" at entry {seq}" if seq else ""))
    if args.anchor:
        anchored, anchor_reason = anchors.check(audit, args.anchor, os.getenv("GATE_ANCHOR_KEY"))
        print(("OK    " if anchored else "BROKEN") + f" anchor - {anchor_reason}")
        ok = ok and anchored
    return 0 if ok else 1


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="toolgate",
        description="Enforce what an agent may do, one tool call at a time.")
    parser.add_argument("--version", action="version", version=f"toolgate {__version__}")
    sub = parser.add_subparsers(dest="command")

    run_cmd = sub.add_parser("run", help="start the gate in front of a tool server")
    run_cmd.add_argument("--server", required=True, help="path to the MCP tool server")
    run_cmd.add_argument("--workspace", default="workspace", help="files the agent may touch")
    run_cmd.add_argument("--audit", default="captures/audit.jsonl", help="where the chain is written")

    verify_cmd = sub.add_parser("verify", help="check the audit chain for edits")
    verify_cmd.add_argument("--audit", default="captures/audit.jsonl")
    verify_cmd.add_argument("--anchor", help="also compare against an anchor file")

    http_cmd = sub.add_parser("serve-http", help="gate a remote MCP server over Streamable HTTP")
    http_cmd.add_argument("--upstream", required=True, help="the MCP server URL, e.g. http://127.0.0.1:9100/mcp")
    http_cmd.add_argument("--listen", default="127.0.0.1:8766", help="where the gate listens (loopback only)")
    http_cmd.add_argument("--workspace", default="workspace")
    http_cmd.add_argument("--audit", default="captures/audit.jsonl")

    anchor_cmd = sub.add_parser("anchor", help="remember the current head somewhere else")
    anchor_cmd.add_argument("--audit", default="captures/audit.jsonl")
    anchor_cmd.add_argument("--out", required=True, help="where to write the anchor note")

    args = parser.parse_args(argv)
    if args.command == "run":
        try:
            Proxy(args.server, workspace=args.workspace, audit_path=args.audit).serve()
        except (FileNotFoundError, ChainBroken) as error:
            print(f"toolgate: {error}", file=sys.stderr)
            return 1
        return 0
    if args.command == "verify":
        return _verify(args)
    if args.command == "serve-http":
        from .http_gate import serve

        try:
            serve(args.upstream, args.workspace, args.audit, args.listen)
        except (ValueError, ChainBroken, OSError) as error:
            print(f"toolgate: {error}", file=sys.stderr)
            return 1
        return 0
    if args.command == "anchor":
        try:
            record = anchors.make_anchor(args.audit, args.out, os.getenv("GATE_ANCHOR_KEY"))
        except (OSError, ValueError) as error:
            print(f"toolgate: cannot anchor: {error}", file=sys.stderr)
            return 1
        print(f"anchored {args.audit} at entry {record['count']} -> {args.out}" +
              (" (signed)" if record["signature"] else ""))
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

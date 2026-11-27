"""Command line: run the gate in front of a tool server, or verify its log."""

from __future__ import annotations

import argparse
import pathlib

from .audit import verify
from .proxy import Proxy


def main(argv=None):
    parser = argparse.ArgumentParser(prog="toolgate",
                                     description="Enforce what an agent may do, one tool call at a time.")
    sub = parser.add_subparsers(dest="command")

    run = sub.add_parser("run", help="start the gate in front of a tool server")
    run.add_argument("--server", required=True, help="path to the MCP tool server")
    run.add_argument("--workspace", default="workspace", help="files the agent may touch")
    run.add_argument("--audit", default="captures/audit.jsonl", help="where the chain is written")

    check = sub.add_parser("verify", help="check the audit chain for edits")
    check.add_argument("--audit", default="captures/audit.jsonl")

    args = parser.parse_args(argv)
    if args.command == "run":
        Proxy(args.server, workspace=args.workspace, audit_path=args.audit).serve()
        return 0
    if args.command == "verify":
        ok, reason, seq = verify(pathlib.Path(args.audit))
        print(("OK    " if ok else "BROKEN") + f" {args.audit} - {reason}" +
              (f" at entry {seq}" if seq else ""))
        return 0 if ok else 1
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

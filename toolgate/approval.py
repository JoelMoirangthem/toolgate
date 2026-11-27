"""Approval tickets: one exact action, once, before a deadline.

A ticket says exactly one thing:

    "A human said yes to THIS tool, with THESE arguments, against THIS tool
     description, once, before this moment."

Change the arguments, rewrite the description, reuse the ticket or wait a minute
and verification fails. Nothing here is cryptography theatre: sha256 over a
canonical string, and a dict of unused tickets.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass

from .hashing import canonical, digest

TTL_SECONDS = 60


def arguments_digest(tool_name: str, arguments) -> str:
    """The exact action: tool name + canonical arguments."""
    return digest(str(tool_name) + "\n" + canonical(arguments if arguments is not None else {}))


def description_digest(tool) -> str:
    """What the tool claims to be: name, description and input schema.

    A server that quietly rewrites its description or schema after approval
    changes this digest, so the old ticket stops matching. That closes the
    rug-pull class of attack.
    """
    tool = tool if isinstance(tool, dict) else {}
    return digest(canonical({
        "name": tool.get("name"),
        "description": tool.get("description"),
        "inputSchema": tool.get("inputSchema"),
    }))


def tool_name(tool) -> str:
    if isinstance(tool, dict):
        return str(tool.get("name") or "")
    return str(tool)


@dataclass
class Ticket:
    token: str
    tool: str
    arguments_digest: str
    description_digest: str
    expires_at: float
    used: bool = False

    def seconds_left(self, now=None) -> float:
        return self.expires_at - (time.time() if now is None else now)


def new_ticket(tool, arguments, ttl: float = TTL_SECONDS) -> Ticket:
    name = tool_name(tool)
    return Ticket(
        token=secrets.token_hex(8),
        tool=name,
        arguments_digest=arguments_digest(name, arguments),
        description_digest=description_digest(tool),
        expires_at=time.time() + max(0.0, ttl),
    )


class ApprovalStore:
    """Tickets live in memory, are single use, and do not accumulate forever."""

    def __init__(self):
        self.tickets: dict[str, Ticket] = {}

    def remember(self, ticket: Ticket) -> None:
        self.prune()
        self.tickets[ticket.token] = ticket

    def prune(self, now=None) -> int:
        """Drop used or expired tickets; returns how many were dropped."""
        stale = [token for token, ticket in self.tickets.items()
                 if ticket.used or ticket.seconds_left(now) <= 0]
        for token in stale:
            del self.tickets[token]
        return len(stale)

    def verify(self, ticket, tool, arguments, now=None) -> tuple[bool, str]:
        if ticket is None:
            return False, "no approval given"
        if ticket.used:
            return False, "approval was already used"
        if ticket.seconds_left(now) <= 0:
            return False, "approval expired"
        if arguments_digest(ticket.tool, arguments) != ticket.arguments_digest:
            return False, "arguments changed after approval"
        if description_digest(tool) != ticket.description_digest:
            return False, "tool description changed after approval"
        return True, "approved for exactly this action"

    def consume(self, ticket, tool, arguments, now=None) -> tuple[bool, str]:
        ok, reason = self.verify(ticket, tool, arguments, now=now)
        if ok:
            ticket.used = True
            self.tickets.pop(ticket.token, None)
        return ok, reason

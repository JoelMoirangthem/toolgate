"""Day 5 - approval that cannot be reused, swapped or outlived.

An approval is a small ticket. It says exactly one thing:

    "A human said yes to THIS tool, with THESE arguments, against THIS tool
     description, once, before this moment."

Anything else - a different path, a rewritten description, a second use, a
minute later - fails verification. That is what turns 'ask' into something you
can safely remember for a moment.

Nothing here is cryptography theatre: sha256 over a canonical string, and a
dict of unused tickets is enough.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from dataclasses import dataclass, field

TTL_SECONDS = 60


def canonical(value) -> str:
    """One string for any value, independent of key order or spacing."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def arguments_digest(tool_name: str, arguments) -> str:
    """The exact action: name + canonical arguments."""
    return digest(tool_name + "\n" + canonical(arguments or {}))


def description_digest(tool) -> str:
    """What the tool claims it is: name, description and input schema.

    If a server quietly rewrites its description or schema after approval, this
    digest changes and the old ticket no longer matches. That closes the
    rug-pull class of attack (approve a harmless tool, then change it).
    """
    tool = tool or {}
    return digest(canonical({
        "name": tool.get("name"),
        "description": tool.get("description"),
        "inputSchema": tool.get("inputSchema"),
    }))


@dataclass
class Ticket:
    token: str
    tool: str
    arguments_digest: str
    description_digest: str
    expires_at: float
    used: bool = False
    decided: bool = field(default=False)

    def seconds_left(self, now=None) -> float:
        return self.expires_at - (time.time() if now is None else now)


def new_ticket(tool, arguments, ttl: float = TTL_SECONDS) -> Ticket:
    return Ticket(
        token=secrets.token_hex(8),
        tool=tool.get("name") if isinstance(tool, dict) else str(tool),
        arguments_digest=arguments_digest(
            tool.get("name") if isinstance(tool, dict) else str(tool), arguments),
        description_digest=description_digest(tool),
        expires_at=time.time() + ttl,
    )


class ApprovalStore:
    """Tickets live in memory and are single use."""

    def __init__(self):
        self.tickets: dict[str, Ticket] = {}

    def remember(self, ticket: Ticket) -> None:
        self.tickets[ticket.token] = ticket

    def verify(self, ticket: Ticket, tool, arguments, now=None) -> tuple[bool, str]:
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

    def consume(self, ticket: Ticket, tool, arguments, now=None) -> tuple[bool, str]:
        ok, reason = self.verify(ticket, tool, arguments, now=now)
        if ok:
            ticket.used = True
        return ok, reason

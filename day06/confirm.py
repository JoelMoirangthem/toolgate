"""Day 6 - typed confirmation, so a stray click cannot approve anything.

A button proves that *something* clicked. Typing the last four characters of
the approval token proves that a person looked at this specific request, because
those four characters exist only on this dialog.
"""

from __future__ import annotations

SUFFIX_LENGTH = 4


def suffix_ok(typed: str, token: str, length: int = SUFFIX_LENGTH) -> bool:
    """True only when what was typed matches the end of this ticket's token."""
    cleaned = "".join((typed or "").split()).lower()
    if not cleaned or not token:
        return False
    return token.lower().endswith(cleaned) and len(cleaned) >= min(length, len(token))

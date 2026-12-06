"""Structural place-name hygiene shared by the router and planner.

This is deliberately not a keyword or language list. A place name is a short
label; question marks, newlines, and long prose are structural signals that a
field captured a question or instruction instead.
"""

MAX_PLACE_LENGTH = 80


def normalize_place(value: str | None) -> str:
    """Collapse whitespace so equivalent place names compare cleanly."""
    return " ".join((value or "").split()).strip()


def is_place_like(value: str | None) -> bool:
    """Reject sentence-shaped values without relying on language keywords."""
    raw = (value or "").strip()
    if not raw or "\n" in raw or "\r" in raw or "?" in raw:
        return False
    return len(normalize_place(raw)) <= MAX_PLACE_LENGTH

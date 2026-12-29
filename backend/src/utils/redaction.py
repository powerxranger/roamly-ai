"""Redact secrets from logs and client-visible error details."""

from __future__ import annotations

import re
from typing import Any

_PATTERNS = (
    (re.compile(r"(?i)([?&](?:tavilyapikey|api[_-]?key|key|token|secret)=)[^&\s'\"<>]+"), r"\1[redacted]"),
    (re.compile(r"(?i)(authorization:\s*bearer\s+)[^\s'\",}]+"), r"\1[redacted]"),
    (re.compile(r"\b(sk-[A-Za-z0-9_-]{8,})"), "[redacted]"),
    (re.compile(r"\b(AIza[0-9A-Za-z_-]{12,})"), "[redacted]"),
    (re.compile(r"\b(tvly-[A-Za-z0-9_-]{8,})"), "[redacted]"),
    (
        re.compile(
            r"((?:postgresql|postgres|mysql|redis)://[^:/@\s]+:)([^@\s]+)(@)",
            re.IGNORECASE,
        ),
        r"\1[redacted]\3",
    ),
)


def redact_secrets(value: Any) -> str:
    """Return text with common API keys, tokens, and DSN passwords masked."""
    text = str(value)
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text

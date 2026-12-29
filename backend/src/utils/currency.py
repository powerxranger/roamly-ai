"""Currency hints and budget normalization so planner agents agree on one currency.

The router LLM picks the trip currency from the traveler's request and origin
(``Intent.currency_code``). This module turns that code into prompt wording,
offers a small regex fallback for explicit amounts, and normalizes the itemised
budget line so every component carries the same currency label as its total.
"""

from __future__ import annotations

import re

# Common ISO 4217 codes recognised next to amounts (the router may return others).
CURRENCY_CODES = (
    "AUD",
    "CAD",
    "NZD",
    "SGD",
    "HKD",
    "USD",
    "GBP",
    "EUR",
    "JPY",
    "INR",
    "CHF",
    "AED",
    "THB",
    "IDR",
    "MYR",
    "SEK",
    "NOK",
    "DKK",
    "ISK",
    "ZAR",
)

# Currency symbols we can recognise next to an amount. Dollar-style codes share
# '$', so a named code (AUD, CAD, ...) always wins over a bare dollar symbol.
SYMBOLS = {"$": "USD", "£": "GBP", "€": "EUR", "¥": "JPY", "₹": "INR"}
SYMBOL_FOR_CODE = {code: symbol for symbol, code in SYMBOLS.items()}
DOLLAR_CODES = frozenset({"USD", "AUD", "CAD", "NZD", "SGD", "HKD"})

_CODE_ALT = "|".join(CURRENCY_CODES)
_CODE_IN_TEXT_RE = re.compile(rf"\b({_CODE_ALT})\b", re.I)
_PREFIX_DOLLAR_RE = re.compile(
    r"(?<![A-Za-z])(AU|A|CA|C|SG|S|NZ|US|HK)\$\s*(?=\d)"
)
_PREFIX_DOLLAR_CODES = {
    "AU": "AUD",
    "A": "AUD",
    "CA": "CAD",
    "C": "CAD",
    "SG": "SGD",
    "S": "SGD",
    "NZ": "NZD",
    "US": "USD",
    "HK": "HKD",
}
_SYMBOL_AMOUNT_RE = re.compile(r"(?<![A-Za-z])([$£€¥₹])\s*(?=\d)")

# A currency marker immediately before an amount in the itemised breakdown.
_CURRENCY_TOKEN_RE = re.compile(
    rf"(?<![A-Za-z])(?:(?:{_CODE_ALT})(?:\s*\$)?|(?:AU|A|CA|C|SG|S|NZ|US|HK)\$|[$£€¥₹])\s*(?=\d)",
    re.I,
)


def resolve_currency(code: str | None, *, query: str = "") -> str | None:
    """Use the router's ISO code when valid, otherwise read an explicit amount."""
    if code:
        cleaned = str(code).strip().upper()
        if len(cleaned) == 3 and cleaned.isalpha():
            return cleaned
    return detect_currency(query)


def detect_currency(text: str | None) -> str | None:
    """Fallback when the router returned no code: read an explicit code or symbol."""
    raw = str(text or "")
    code_match = _CODE_IN_TEXT_RE.search(raw)
    if code_match:
        return code_match.group(1).upper()
    for symbol in ("£", "€", "¥", "₹"):
        if re.search(rf"{re.escape(symbol)}\s*\d", raw):
            return SYMBOLS[symbol]
    # A bare '$' is ambiguous (USD, AUD, CAD, ...); let the router decide.
    return None


def currency_rule(code: str | None) -> str:
    """One-line prompt instruction so every agent quotes the same currency."""
    if not code:
        return (
            "Use ONE clear currency for every price — the traveler's stated currency "
            "when they named one, otherwise USD ($) — and label it with the "
            "same symbol or code each time. Never mix currencies within the plan."
        )
    normalized = str(code).strip().upper()
    if normalized in DOLLAR_CODES and normalized != "USD":
        label = f"{normalized} (write '{normalized}', not a bare '$')"
    elif normalized in SYMBOL_FOR_CODE:
        label = f"{normalized} ({SYMBOL_FOR_CODE[normalized]})"
    else:
        label = normalized
    return f"Quote every price in {label}. Never mix currencies within the plan."


def _target(total: str, currency_hint: str | None) -> tuple[str, bool]:
    """Return (marker, is_code) for the budget's total currency."""
    code_match = _CODE_IN_TEXT_RE.search(total)
    if code_match:
        return code_match.group(1).upper(), True

    prefix_match = _PREFIX_DOLLAR_RE.search(total)
    if prefix_match:
        return _PREFIX_DOLLAR_CODES[prefix_match.group(1).upper()], True

    symbol_match = _SYMBOL_AMOUNT_RE.search(total)
    if symbol_match:
        symbol = symbol_match.group(1)
        if symbol == "$":
            hint = (currency_hint or "").upper()
            if hint in DOLLAR_CODES and hint != "USD":
                return hint, True
        return symbol, False

    hint = (currency_hint or "").upper()
    if hint:
        if hint == "USD":
            return "$", False
        if hint in SYMBOL_FOR_CODE:
            return SYMBOL_FOR_CODE[hint], False
        return hint, True
    return "$", False


def normalize_budget_currency(
    budget: str | None, currency_hint: str | None = None
) -> str | None:
    """Make the itemised budget components use the same currency label as its total.

    Examples:
        "Per person: AUD 1,300 = flights $700 + stays $270"
        -> "Per person: AUD 1,300 = flights AUD 700 + stays AUD 270"
        "Total for 2: €1,650 = flights £300 + stays $600"
        -> "Total for 2: €1,650 = flights €300 + stays €600"
    """
    if not budget or "=" not in budget:
        return budget
    total, breakdown = budget.split("=", 1)
    target, is_code = _target(total, currency_hint)
    replacement = f"{target} " if is_code else target
    new_breakdown = _CURRENCY_TOKEN_RE.sub(replacement, breakdown)
    if is_code:
        new_breakdown = re.sub(
            rf"\b{re.escape(target)}\s+{re.escape(target)}\b",
            target,
            new_breakdown,
        )

    new_total = total
    if is_code and target in DOLLAR_CODES and target != "USD":
        # Upgrade ambiguous bare '$' (and A$/AU$/US$ forms) to the explicit code.
        new_total = _PREFIX_DOLLAR_RE.sub(f"{target} ", total)
        new_total = re.sub(r"(?<![A-Za-z])\$\s*(?=\d)", f"{target} ", new_total)
    total_has_marker = bool(
        _CURRENCY_TOKEN_RE.search(new_total)
        or _SYMBOL_AMOUNT_RE.search(new_total)
        or _PREFIX_DOLLAR_RE.search(new_total)
    )
    if not total_has_marker:
        matches = list(re.finditer(r"\d[\d,]*(?:\.\d+)?", new_total))
        if matches:
            last = matches[-1]
            new_total = (
                new_total[: last.start()]
                + replacement
                + last.group(0)
                + new_total[last.end() :]
            )
    breakdown_has_marker = bool(
        _CURRENCY_TOKEN_RE.search(breakdown) or _SYMBOL_AMOUNT_RE.search(breakdown)
    )
    if not breakdown_has_marker:
        new_breakdown = re.sub(
            r"\d[\d,]*(?:\.\d+)?",
            lambda match: f"{replacement}{match.group(0)}",
            breakdown,
        )
    return f"{new_total}={new_breakdown}"

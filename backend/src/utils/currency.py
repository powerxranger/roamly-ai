"""Currency hints and budget normalization so every planner agent agrees on one currency.

Travel plans used to mix currencies: flights quoted in pounds, hotels in euros,
and the budget total in Australian dollars with bare '$' components. The
helpers here pick one currency for the trip and normalise the budget line so
every amount carries the same label.
"""

from __future__ import annotations

import re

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
_DOLLAR_CODES = {"AUD", "CAD", "NZD", "SGD", "HKD", "USD"}

# How to name the currency in prompts. Dollar-style codes are spelled out
# because a bare '$' is ambiguous across USD, AUD, CAD, NZD, and SGD.
_DISPLAY = {
    "USD": "USD ($)",
    "AUD": "AUD (label amounts as 'AUD', not a bare '$')",
    "CAD": "CAD (label amounts as 'CAD', not a bare '$')",
    "NZD": "NZD (label amounts as 'NZD', not a bare '$')",
    "SGD": "SGD (label amounts as 'SGD', not a bare '$')",
    "HKD": "HKD (label amounts as 'HKD', not a bare '$')",
    "GBP": "GBP (£)",
    "EUR": "EUR (€)",
    "JPY": "JPY (¥)",
    "INR": "INR (₹)",
}
_SYMBOL_FOR_CODE = {
    "USD": "$",
    "GBP": "£",
    "EUR": "€",
    "JPY": "¥",
    "INR": "₹",
}

_ORIGIN_CURRENCY = {
    "sydney": "AUD",
    "melbourne": "AUD",
    "brisbane": "AUD",
    "perth": "AUD",
    "adelaide": "AUD",
    "auckland": "NZD",
    "wellington": "NZD",
    "london": "GBP",
    "manchester": "GBP",
    "edinburgh": "GBP",
    "glasgow": "GBP",
    "new york": "USD",
    "new york city": "USD",
    "nyc": "USD",
    "boston": "USD",
    "san francisco": "USD",
    "los angeles": "USD",
    "chicago": "USD",
    "seattle": "USD",
    "washington": "USD",
    "miami": "USD",
    "houston": "USD",
    "dallas": "USD",
    "toronto": "CAD",
    "vancouver": "CAD",
    "montreal": "CAD",
    "singapore": "SGD",
    "delhi": "INR",
    "new delhi": "INR",
    "mumbai": "INR",
    "bangalore": "INR",
    "bengaluru": "INR",
    "jaipur": "INR",
    "goa": "INR",
    "kolkata": "INR",
    "chennai": "INR",
    "hyderabad": "INR",
    "pune": "INR",
    "ahmedabad": "INR",
    "tokyo": "JPY",
    "osaka": "JPY",
    "kyoto": "JPY",
    "paris": "EUR",
    "rome": "EUR",
    "lisbon": "EUR",
    "porto": "EUR",
    "madrid": "EUR",
    "barcelona": "EUR",
    "amsterdam": "EUR",
    "berlin": "EUR",
    "munich": "EUR",
    "dubai": "AED",
    "abu dhabi": "AED",
}

_DESTINATION_CURRENCY = {
    "paris": "EUR",
    "france": "EUR",
    "rome": "EUR",
    "italy": "EUR",
    "lisbon": "EUR",
    "porto": "EUR",
    "portugal": "EUR",
    "madrid": "EUR",
    "spain": "EUR",
    "amsterdam": "EUR",
    "netherlands": "EUR",
    "berlin": "EUR",
    "germany": "EUR",
    "tokyo": "JPY",
    "kyoto": "JPY",
    "osaka": "JPY",
    "japan": "JPY",
    "bangkok": "THB",
    "phuket": "THB",
    "thailand": "THB",
    "bali": "IDR",
    "indonesia": "IDR",
    "jakarta": "IDR",
    "london": "GBP",
    "edinburgh": "GBP",
    "united kingdom": "GBP",
    "new york": "USD",
    "nyc": "USD",
    "united states": "USD",
    "singapore": "SGD",
    "dubai": "AED",
    "delhi": "INR",
    "new delhi": "INR",
    "mumbai": "INR",
    "jaipur": "INR",
    "india": "INR",
    "goa": "INR",
}

_CODE_IN_TEXT_RE = re.compile(r"\b(" + "|".join(CURRENCY_CODES) + r")\b", re.I)
_PREFIX_DOLLAR_RE = re.compile(r"(?<![A-Za-z])(AU|A|CA|C|SG|S|NZ|US|HK)\$\s*(?=\d)", re.I)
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
    r"(?<![A-Za-z])(?:"
    r"(?:AUD|CAD|NZD|SGD|HKD|USD|GBP|EUR|JPY|INR|CHF|AED|THB|IDR|MYR|SEK|NOK|DKK|ISK|ZAR)(?:\s*\$)?"
    r"|(?:AU|A|CA|C|SG|S|NZ|US|HK)\$"
    r"|\$|£|€|¥|₹"
    r")\s*(?=\d)",
    re.I,
)


def _normalize_text(text: object) -> str:
    return " ".join(str(text or "").lower().replace(",", " ").split())


def _origin_code(origin: str) -> str | None:
    cleaned = _normalize_text(origin)
    if not cleaned:
        return None
    for city, code in _ORIGIN_CURRENCY.items():
        if city in cleaned:
            return code
    return None


def preferred_currency(
    *, query: str = "", origin: str = "", destination: str = ""
) -> str | None:
    """Pick one ISO currency code for prices in this trip.

    Priority: an explicit ISO code in the request, then a currency symbol with
    an origin-aware dollar choice, then the origin city's currency, then a
    small destination-country map.
    """
    text = str(query or "")
    code_match = _CODE_IN_TEXT_RE.search(text)
    if code_match:
        return code_match.group(1).upper()

    origin_code = _origin_code(origin)
    if "$" in text:
        if origin_code in _DOLLAR_CODES:
            return origin_code
        return "USD"
    for symbol, code in (("£", "GBP"), ("€", "EUR"), ("₹", "INR"), ("¥", "JPY")):
        if symbol in text:
            return code

    if origin_code:
        return origin_code

    destination_text = _normalize_text(destination)
    if destination_text:
        for place, code in _DESTINATION_CURRENCY.items():
            if place in destination_text:
                return code
    return None


def currency_rule(code: str | None) -> str:
    """One-line prompt instruction so every agent quotes the same currency."""
    if code:
        normalized = code.upper()
        if normalized in _DISPLAY:
            return (
                f"Quote every price in {_DISPLAY[normalized]}. Never mix currencies "
                "within the plan."
            )
        return (
            f"Quote every price in {normalized}, labelled with that currency code. "
            "Never mix currencies within the plan."
        )
    return (
        "Use ONE clear currency for every price — the traveler's stated currency when "
        "they named one, otherwise the local currency — and label it with the same "
        "symbol or code each time. Never mix currencies within the plan."
    )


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
            if hint in _DOLLAR_CODES and hint != "USD":
                return hint, True
        return symbol, False

    hint = (currency_hint or "").upper()
    if hint:
        if hint == "USD":
            return "$", False
        if hint in _SYMBOL_FOR_CODE:
            return _SYMBOL_FOR_CODE[hint], False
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
    if is_code and target in _DOLLAR_CODES and target != "USD":
        # Upgrade ambiguous bare '$' (and A$/AU$/US$ forms) to the explicit code.
        new_total = re.sub(
            r"(?<![A-Za-z])\$\s*(?=\d)", f"{target} ", new_total
        )
        new_total = re.sub(
            r"(?<![A-Za-z])(?:AU|A|CA|C|SG|S|NZ|US|HK)\$\s*(?=\d)",
            f"{target} ",
            new_total,
        )
    return f"{new_total}={new_breakdown}"

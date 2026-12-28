"""Deterministic reconciliation for the compact itemized budget line.

LLMs are good at choosing budget components but unreliable at summing them and
at keeping the stays line in sync with the listed hotel rates. This helper
recomputes stays from the selected hotel list, refreshes the total, and leaves
unparseable budget strings untouched.
"""

from __future__ import annotations

import re
from typing import Any

NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
STAY_LABEL_RE = re.compile(r"\b(stay|stays|hotel|hotels|lodging|accommodation|accommodations)\b", re.I)


def _number(text: str) -> float | None:
    match = NUMBER_RE.search(str(text or ""))
    if not match:
        return None
    try:
        return float(match.group(0).replace(",", ""))
    except ValueError:
        return None


def _midpoint_rate(price_range: Any) -> float | None:
    numbers = [
        float(value.replace(",", ""))
        for value in NUMBER_RE.findall(str(price_range or ""))
    ]
    if not numbers:
        return None
    if len(numbers) >= 2:
        return (numbers[0] + numbers[1]) / 2
    return numbers[0]


def _format_amount(value: float, *, indian: bool = False) -> str:
    rounded = round(float(value), 2)
    if rounded == int(rounded):
        rounded = int(rounded)
        if indian:
            digits = str(abs(rounded))
            if len(digits) > 3:
                last_three = digits[-3:]
                rest = digits[:-3]
                groups: list[str] = []
                while len(rest) > 2:
                    groups.insert(0, rest[-2:])
                    rest = rest[:-2]
                if rest:
                    groups.insert(0, rest)
                digits = ",".join(groups + [last_three])
            return ("-" if rounded < 0 else "") + digits
        return f"{rounded:,}"
    return f"{rounded:,.2f}"


def _stay_total(
    hotel_data: list[dict[str, Any]] | None,
    total_nights: int | None,
) -> float | None:
    hotels = [hotel for hotel in (hotel_data or []) if isinstance(hotel, dict)]
    if not hotels:
        return None

    stays = [hotel for hotel in hotels if hotel.get("nights")]
    if stays:
        total = 0.0
        for hotel in stays:
            nights = int(hotel.get("nights") or 0)
            rate = _midpoint_rate(hotel.get("price_range"))
            if nights <= 0 or rate is None:
                return None
            total += nights * rate
        return total

    if not total_nights or total_nights <= 0:
        return None
    rate = _midpoint_rate(hotels[0].get("price_range"))
    if rate is None:
        return None
    return rate * total_nights


def reconcile_budget_line(
    estimated_budget: str | None,
    hotel_data: list[dict[str, Any]] | None,
    *,
    total_nights: int | None = None,
) -> str | None:
    """Recompute the stays component and total from the listed hotel rates.

    Returns the original string when it is not a parseable itemized budget or
    when no hotel rate can be read.
    """
    text = str(estimated_budget or "").strip()
    if not text or "=" not in text or " + " not in text:
        return estimated_budget

    left, right = text.split("=", 1)
    parts = [part.strip() for part in right.split(" + ") if part.strip()]
    if len(parts) < 2:
        return estimated_budget

    stay_total = _stay_total(hotel_data, total_nights)
    if stay_total is None:
        return estimated_budget

    stay_index = next(
        (index for index, part in enumerate(parts) if STAY_LABEL_RE.search(part)),
        None,
    )
    if stay_index is None:
        return estimated_budget

    indian = "₹" in left or "₹" in right or "INR" in left.upper() or "INR" in right.upper()
    values: list[float] = []
    rebuilt_parts: list[str] = []
    for index, part in enumerate(parts):
        base = re.sub(r"\s*\([^)]*\)", "", part).strip()
        match = NUMBER_RE.search(base)
        if index == stay_index:
            amount = round(stay_total, 2)
            label_match = NUMBER_RE.search(base)
            prefix = base[: label_match.start()].strip() if label_match else "stays"
            separator = "" if prefix.endswith(("$", "£", "€", "₹")) else " "
            rebuilt = f"{prefix}{separator}{_format_amount(amount, indian=indian)}".strip()
            values.append(amount)
            rebuilt_parts.append(rebuilt)
            continue
        if not match:
            return estimated_budget
        amount = float(match.group(0).replace(",", ""))
        values.append(amount)
        rebuilt_parts.append(part)

    total = round(sum(values), 2)
    left_numbers = list(NUMBER_RE.finditer(left))
    if not left_numbers:
        return estimated_budget
    last = left_numbers[-1]
    rebuilt_left = left[: last.start()] + _format_amount(total, indian=indian) + left[last.end() :]
    return f"{rebuilt_left.strip()} = {' + '.join(rebuilt_parts)}"

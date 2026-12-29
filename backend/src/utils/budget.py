"""Deterministic budget assembly from structured budget items.

The itinerary agent emits structured budget items (category, label, amount)
instead of relying on prose parsing. This helper replaces the lodging amount
with the deterministic sum of nights x listed hotel midpoint rates and formats
the one-line budget with a total that equals the sum of its components.
"""

from __future__ import annotations

import re
from typing import Any

from src.utils.currency import SYMBOL_FOR_CODE

_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _midpoint_rate(price_range: Any) -> float | None:
    numbers = [
        float(value.replace(",", ""))
        for value in _NUMBER_RE.findall(str(price_range or ""))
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


def _selected_single_hotel(
    hotels: list[dict[str, Any]], selected_stay: str | None
) -> dict[str, Any]:
    """Pick the hotel option named by stay_choice, falling back to the first."""
    wanted = str(selected_stay or "").strip().lower()
    if wanted:
        for hotel in hotels:
            name = str(hotel.get("name") or "").strip().lower()
            if name and (name == wanted or name in wanted or wanted in name):
                return hotel
    return hotels[0]


def _stay_total(
    hotel_data: list[dict[str, Any]] | None,
    total_nights: int | None,
    selected_stay: str | None = None,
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
    chosen = _selected_single_hotel(hotels, selected_stay)
    rate = _midpoint_rate(chosen.get("price_range"))
    if rate is None:
        return None
    return rate * total_nights


def budget_marker(currency: str | None) -> str:
    """Currency prefix used in the budget line, e.g. '$', '₹', 'AUD '."""
    code = str(currency or "USD").strip().upper()
    if code == "USD":
        return "$"
    if code in SYMBOL_FOR_CODE:
        return SYMBOL_FOR_CODE[code]
    return f"{code} "


def _reconciled_items(
    items: list[dict[str, Any]] | None,
    hotel_data: list[dict[str, Any]] | None,
    total_nights: int | None,
    selected_stay: str | None,
) -> list[dict[str, Any]] | None:
    normalized: list[dict[str, Any]] = []
    for item in items or []:
        if hasattr(item, "model_dump"):
            item = item.model_dump()
        if not isinstance(item, dict):
            continue
        category = str(item.get("category") or "other").strip().lower()
        label = str(item.get("label") or "").strip()
        try:
            amount = float(item.get("amount"))
        except (TypeError, ValueError):
            return None
        normalized.append(
            {
                "category": category,
                "label": label or category.replace("_", " "),
                "amount": max(amount, 0.0),
            }
        )
    if not normalized:
        return None

    stay_total = _stay_total(hotel_data, total_nights, selected_stay)
    if stay_total is not None:
        stay_indices = [
            index
            for index, item in enumerate(normalized)
            if item["category"] == "stays"
        ]
        if stay_indices:
            first = stay_indices[0]
            normalized[first]["amount"] = round(stay_total, 2)
            normalized = [
                item
                for index, item in enumerate(normalized)
                if index == first or item["category"] != "stays"
            ]
        else:
            normalized.append(
                {"category": "stays", "label": "stays", "amount": round(stay_total, 2)}
            )
    return normalized


def reconcile_budget_items(
    items: list[dict[str, Any]] | None,
    *,
    hotel_data: list[dict[str, Any]] | None = None,
    total_nights: int | None = None,
    selected_stay: str | None = None,
) -> list[dict[str, Any]]:
    """Return structured budget items with the stays line reconciled."""
    return _reconciled_items(items, hotel_data, total_nights, selected_stay) or []


def budget_total(
    items: list[dict[str, Any]] | None,
    *,
    hotel_data: list[dict[str, Any]] | None = None,
    total_nights: int | None = None,
    selected_stay: str | None = None,
) -> float | None:
    """Reconciled total for structured budget items, or None if unparseable."""
    normalized = _reconciled_items(items, hotel_data, total_nights, selected_stay)
    if not normalized:
        return None
    return round(sum(item["amount"] for item in normalized), 2)


def format_budget(
    items: list[dict[str, Any]] | None,
    *,
    basis: str | None = None,
    currency: str | None = None,
    hotel_data: list[dict[str, Any]] | None = None,
    total_nights: int | None = None,
    selected_stay: str | None = None,
) -> str | None:
    """Format a reconciled one-line budget from structured items.

    Returns None when no structured items are supplied so callers can fall back
    to the model's estimated_budget string.
    """
    normalized = _reconciled_items(items, hotel_data, total_nights, selected_stay)
    if not normalized:
        return None

    total = round(sum(item["amount"] for item in normalized), 2)
    marker = budget_marker(currency)
    indian = str(currency or "").strip().upper() == "INR"
    basis_text = str(basis or "Total").strip().rstrip(":") or "Total"
    parts = [
        f"{item['label']} {marker}{_format_amount(item['amount'], indian=indian)}"
        for item in normalized
    ]
    return (
        f"{basis_text}: {marker}{_format_amount(total, indian=indian)} = "
        + " + ".join(parts)
    )

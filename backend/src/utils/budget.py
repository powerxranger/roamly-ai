"""Deterministic budget assembly from structured budget items.

The itinerary agent emits structured budget items (category, label, amount)
instead of relying on prose parsing. This helper replaces the lodging amount
with the deterministic sum of nights x listed hotel midpoint rates and formats
the one-line budget with a total that equals the sum of its components.
"""

from __future__ import annotations

import re
from typing import Any

from src.config.settings import BUDGET_SOFT_CATEGORIES, HOTEL_BUDGET_SHARE
from src.utils.currency import SYMBOL_FOR_CODE

_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")

# Hotels run in parallel with flights and weather, so lodging is checked against
# a configurable share of the party budget rather than an arbitrary full-cap
# comparison. The itinerary agent still reconciles the exact final total.
STAY_BUDGET_SHARE = HOTEL_BUDGET_SHARE

# Categories that may be trimmed deterministically when a cap retry still
# overshoots. Stays, transport, and food are negotiated by the itinerary model.
_SOFT_BUDGET_CATEGORIES = BUDGET_SOFT_CATEGORIES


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


def nightly_rate_midpoint(price_range: Any) -> float | None:
    """Midpoint of a hotel nightly price range, or None when unparseable."""
    return _midpoint_rate(price_range)


def stay_budget_nightly_cap(
    budget_amount: float | None,
    budget_scope: str | None,
    traveler_count: int | None,
    total_nights: int | None,
) -> float | None:
    """Affordable nightly stay rate from a trip budget cap, or None if unknown."""
    try:
        amount = float(budget_amount or 0)
    except (TypeError, ValueError):
        return None
    if amount <= 0 or not total_nights or total_nights <= 0:
        return None
    scope = str(budget_scope or "unspecified").strip().lower()
    count = traveler_count if isinstance(traveler_count, int) and traveler_count > 0 else None
    party_budget = amount * count if scope == "per_person" and count else amount
    return round(party_budget * STAY_BUDGET_SHARE / total_nights, 2)


def clamp_budget_items_to_cap(
    items: list[dict[str, Any]] | None,
    *,
    cap: float | None,
    hotel_data: list[dict[str, Any]] | None = None,
    total_nights: int | None = None,
    selected_stay: str | None = None,
    budget_scope: str | None = "total",
    traveler_count: int | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Trim soft budget categories toward a hard cap.

    Returns the reconciled (possibly trimmed) items and whether anything changed.
    Core categories (stays, transport, food, local transport) are never trimmed;
    the caller decides how to handle any remaining overshoot.
    """
    normalized = _reconciled_items(
        items,
        hotel_data,
        total_nights,
        selected_stay,
        budget_scope=budget_scope,
        traveler_count=traveler_count,
    ) or []
    if not normalized or cap is None:
        return normalized, False
    total = round(sum(item["amount"] for item in normalized), 2)
    if total <= cap + 0.01:
        return normalized, False

    remaining = round(total - cap, 2)
    trimmed = False
    for category in _SOFT_BUDGET_CATEGORIES:
        for item in normalized:
            if remaining <= 0.01:
                break
            if item["category"] == category and item["amount"] > 0:
                cut = min(item["amount"], remaining)
                item["amount"] = round(item["amount"] - cut, 2)
                remaining = round(remaining - cut, 2)
                trimmed = True
    if trimmed:
        normalized = [
            item
            for item in normalized
            if item["amount"] > 0.01 or item["category"] == "stays"
        ]
    return normalized, trimmed


def format_budget_label(value: Any) -> str:
    """Sentence-case a budget component label while preserving acronyms/proper casing."""
    text = " ".join(str(value or "").split())
    if not text:
        return ""
    first_word = text.split(" ", 1)[0]
    if first_word.islower():
        text = text[0].upper() + text[1:]
    return text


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
    wanted = " ".join(str(selected_stay or "").strip().lower().split())
    if wanted:
        for hotel in hotels:
            name = " ".join(str(hotel.get("name") or "").strip().lower().split())
            if name and name == wanted:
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

    with_nights = [hotel for hotel in hotels if hotel.get("nights")]
    if with_nights:
        if len(with_nights) != len(hotels):
            # Mixed night counts (for example one multi-city base missing
            # nights) would silently undercount lodging.
            return None
        total = 0.0
        for hotel in with_nights:
            nights = int(hotel.get("nights") or 0)
            rate = _midpoint_rate(hotel.get("price_range"))
            if nights <= 0 or rate is None:
                return None
            total += nights * rate
        return total

    if any(str(hotel.get("city") or "").strip() for hotel in hotels):
        # Multi-city stays without nights cannot be priced from one city's rate.
        return None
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
    *,
    budget_scope: str | None = "total",
    traveler_count: int | None = None,
) -> list[dict[str, Any]] | None:
    normalized: list[dict[str, Any]] = []
    for item in items or []:
        if hasattr(item, "model_dump"):
            item = item.model_dump()
        if not isinstance(item, dict):
            continue
        category = str(item.get("category") or "other").strip().lower()
        label = format_budget_label(item.get("label") or category.replace("_", " "))
        try:
            amount = float(item.get("amount"))
        except (TypeError, ValueError):
            return None
        normalized.append(
            {
                "category": category,
                "label": label,
                "amount": max(amount, 0.0),
            }
        )
    if not normalized:
        return None

    stay_total = _stay_total(hotel_data, total_nights, selected_stay)
    if stay_total is not None:
        scope = str(budget_scope or "total").strip().lower()
        share = 1
        if scope == "per_person":
            share = traveler_count if isinstance(traveler_count, int) and traveler_count > 0 else 1
        stay_amount = round(stay_total / share, 2)
        stay_indices = [
            index
            for index, item in enumerate(normalized)
            if item["category"] == "stays"
        ]
        if stay_indices:
            first = stay_indices[0]
            normalized[first]["amount"] = stay_amount
            normalized = [
                item
                for index, item in enumerate(normalized)
                if index == first or item["category"] != "stays"
            ]
        else:
            normalized.append(
                {"category": "stays", "label": "Stays", "amount": stay_amount}
            )
    return normalized


def reconcile_budget_items(
    items: list[dict[str, Any]] | None,
    *,
    hotel_data: list[dict[str, Any]] | None = None,
    total_nights: int | None = None,
    selected_stay: str | None = None,
    budget_scope: str | None = "total",
    traveler_count: int | None = None,
) -> list[dict[str, Any]]:
    """Return structured budget items with the stays line reconciled."""
    return (
        _reconciled_items(
            items,
            hotel_data,
            total_nights,
            selected_stay,
            budget_scope=budget_scope,
            traveler_count=traveler_count,
        )
        or []
    )


def budget_total(
    items: list[dict[str, Any]] | None,
    *,
    hotel_data: list[dict[str, Any]] | None = None,
    total_nights: int | None = None,
    selected_stay: str | None = None,
    budget_scope: str | None = "total",
    traveler_count: int | None = None,
) -> float | None:
    """Reconciled total for structured budget items, or None if unparseable."""
    normalized = _reconciled_items(
        items,
        hotel_data,
        total_nights,
        selected_stay,
        budget_scope=budget_scope,
        traveler_count=traveler_count,
    )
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
    budget_scope: str | None = "total",
    traveler_count: int | None = None,
) -> str | None:
    """Format a reconciled one-line budget from structured items.

    Returns None when no structured items are supplied so callers can fall back
    to the model's estimated_budget string.
    """
    normalized = _reconciled_items(
        items,
        hotel_data,
        total_nights,
        selected_stay,
        budget_scope=budget_scope,
        traveler_count=traveler_count,
    )
    if not normalized:
        return None

    total = round(sum(item["amount"] for item in normalized), 2)
    marker = budget_marker(currency)
    indian = str(currency or "").strip().upper() == "INR"
    scope = str(budget_scope or "total").strip().lower()
    default_basis = "Per person" if scope == "per_person" else "Total"
    basis_text = (
        format_budget_label(str(basis or default_basis).strip().rstrip(":"))
        or default_basis
    )
    parts = [
        f"{item['label']} {marker}{_format_amount(item['amount'], indian=indian)}"
        for item in normalized
    ]
    return (
        f"{basis_text}: {marker}{_format_amount(total, indian=indian)} = "
        + " + ".join(parts)
    )


def _format_range_number(value: float, *, indian: bool = False) -> str:
    return _format_amount(value, indian=indian)


def stay_budget_note(
    hotel_data: list[dict[str, Any]] | None,
    total_nights: int | None,
    selected_stay: str | None = None,
    *,
    currency: str | None = None,
) -> str | None:
    """Plain-language arithmetic behind the stays line, or None if unavailable.

    Mirrors ``_stay_total``: multi-base stays use each listed night count x its
    nightly rate midpoint; single-city plans use the chosen stay x total nights.
    """
    hotels = [hotel for hotel in (hotel_data or []) if isinstance(hotel, dict)]
    if not hotels:
        return None
    if _stay_total(hotel_data, total_nights, selected_stay) is None:
        return None
    marker = budget_marker(currency)
    indian = str(currency or "").strip().upper() == "INR"
    with_nights = [hotel for hotel in hotels if hotel.get("nights")]
    if with_nights:
        parts: list[str] = []
        total = 0.0
        for hotel in with_nights:
            nights = int(hotel.get("nights") or 0)
            rate = _midpoint_rate(hotel.get("price_range"))
            if rate is None:
                return None
            base = str(hotel.get("city") or hotel.get("name") or "stay").strip()
            total += nights * rate
            unit = "night" if nights == 1 else "nights"
            parts.append(
                f"{base} {nights} {unit} x {marker}{_format_amount(rate, indian=indian)}/night"
            )
        return (
            "Stays: "
            + " + ".join(parts)
            + f" = {marker}{_format_amount(total, indian=indian)} "
            "(nightly rate midpoint of each listed hotel range)"
        )
    chosen = _selected_single_hotel(hotels, selected_stay)
    rate = _midpoint_rate(chosen.get("price_range"))
    if rate is None or not total_nights:
        return None
    total = rate * total_nights
    name = str(chosen.get("name") or "").strip()
    range_text = str(chosen.get("price_range") or "").strip()
    unit = "night" if total_nights == 1 else "nights"
    detail = f"{name} ({range_text})" if name and range_text else (name or range_text or "chosen stay")
    return (
        f"Stays: {total_nights} {unit} x {marker}{_format_amount(rate, indian=indian)}/night "
        f"midpoint of {detail} = {marker}{_format_amount(total, indian=indian)}"
    )


_FLIGHT_LABELS = ("flight", "airfare", "air fare", "air ticket", "air ")
_TRAIN_LABELS = ("train", "rail", "shinkansen", "eurail", "interrail")
_ROAD_LABELS = ("car", "road", "drive", "fuel", "petrol", "rental")
_PER_PERSON_PHRASES = (
    " per person ",
    " per adult ",
    " per traveler ",
    " per traveller ",
    " pp ",
)


def _transport_budget_item(
    items: list[dict[str, Any]] | None, tokens: tuple[str, ...]
) -> dict[str, Any] | None:
    for item in items or []:
        if hasattr(item, "model_dump"):
            item = item.model_dump()
        if not isinstance(item, dict):
            continue
        if str(item.get("category") or "").strip().lower() != "transport":
            continue
        label = str(item.get("label") or "").lower()
        if any(token in label for token in tokens):
            return item
    return None


def _transport_note(
    kind_label: str,
    tokens: tuple[str, ...],
    fare_range: Any,
    items: list[dict[str, Any]] | None,
    *,
    traveler_count: int | None,
    budget_scope: str | None,
    currency: str | None,
) -> str | None:
    range_text = str(fare_range or "").strip()
    numbers = [float(value.replace(",", "")) for value in _NUMBER_RE.findall(range_text)]
    if len(numbers) < 2:
        return None
    lowered = " " + re.sub(r"[^a-z0-9]+", " ", range_text.lower()) + " "
    if not any(phrase in lowered for phrase in _PER_PERSON_PHRASES):
        return None
    item = _transport_budget_item(items, tokens)
    if item is None:
        return None
    try:
        amount = float(item.get("amount"))
    except (TypeError, ValueError):
        return None
    midpoint = (numbers[0] + numbers[1]) / 2
    scope = str(budget_scope or "total").strip().lower()
    travelers = (
        traveler_count if isinstance(traveler_count, int) and traveler_count > 0 else 1
    )
    multiplier = 1 if scope == "per_person" else travelers
    expected = round(midpoint * multiplier, 2)
    if abs(amount - expected) > max(1.0, expected * 0.02):
        return None
    marker = budget_marker(currency)
    indian = str(currency or "").strip().upper() == "INR"
    low = _format_amount(numbers[0], indian=indian)
    high = _format_amount(numbers[1], indian=indian)
    mid = _format_amount(midpoint, indian=indian)
    if multiplier > 1:
        return (
            f"{kind_label}: {multiplier} travelers x {marker}{mid} per-person midpoint "
            f"(listed {marker}{low}-{marker}{high} per person) = "
            f"{marker}{_format_amount(expected, indian=indian)}"
        )
    return (
        f"{kind_label}: {marker}{mid} per-person midpoint "
        f"(listed {marker}{low}-{marker}{high} per person) = "
        f"{marker}{_format_amount(expected, indian=indian)}"
    )


def _transport_notes(
    items: list[dict[str, Any]] | None,
    *,
    flight_data: dict[str, Any] | None = None,
    traveler_count: int | None = None,
    budget_scope: str | None = "total",
    currency: str | None = None,
) -> list[str]:
    data = flight_data or {}
    train_option = (
        data.get("train_option") if isinstance(data.get("train_option"), dict) else {}
    )
    road_option = (
        data.get("road_option") if isinstance(data.get("road_option"), dict) else {}
    )
    notes: list[str] = []
    for kind_label, tokens, fare_range in (
        ("Flights", _FLIGHT_LABELS, data.get("fare_range")),
        ("Rail", _TRAIN_LABELS, train_option.get("fare_range")),
        ("Road", _ROAD_LABELS, road_option.get("fare_range")),
    ):
        note = _transport_note(
            kind_label,
            tokens,
            fare_range,
            items,
            traveler_count=traveler_count,
            budget_scope=budget_scope,
            currency=currency,
        )
        if note:
            notes.append(note)
    return notes


def transport_budget_note(
    items: list[dict[str, Any]] | None,
    *,
    flight_data: dict[str, Any] | None = None,
    traveler_count: int | None = None,
    budget_scope: str | None = "total",
    currency: str | None = None,
) -> str | None:
    """First transport derivation that reconciles with the listed per-person range."""
    notes = _transport_notes(
        items,
        flight_data=flight_data,
        traveler_count=traveler_count,
        budget_scope=budget_scope,
        currency=currency,
    )
    return notes[0] if notes else None


def budget_notes(
    items: list[dict[str, Any]] | None,
    *,
    hotel_data: list[dict[str, Any]] | None = None,
    total_nights: int | None = None,
    selected_stay: str | None = None,
    flight_data: dict[str, Any] | None = None,
    traveler_count: int | None = None,
    budget_scope: str | None = "total",
    currency: str | None = None,
) -> list[str]:
    """Plain-language derivations for the reconciled budget lines."""
    normalized = _reconciled_items(
        items,
        hotel_data,
        total_nights,
        selected_stay,
        budget_scope=budget_scope,
        traveler_count=traveler_count,
    ) or []
    categories = {item["category"] for item in normalized}
    notes: list[str] = []
    if "stays" in categories:
        stay_note = stay_budget_note(
            hotel_data, total_nights, selected_stay, currency=currency
        )
        if stay_note:
            notes.append(stay_note)
    if "transport" in categories:
        notes.extend(
            _transport_notes(
                normalized,
                flight_data=flight_data,
                traveler_count=traveler_count,
                budget_scope=budget_scope,
                currency=currency,
            )
        )
    return notes

"""Deterministic return-logistics helpers for multi-city stays.

Hotels used to be planned before the return airport was known, so a route could
end in Aveiro (or Koh Lanta) and still fly home from Porto (or Phuket) the next
day. These helpers carry the return city into the hotel/itinerary prompts and
reorder an existing return-city stay to the end when the model ignores the
prompt. The check functions give tests and evals a deterministic assertion.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any


def _fold(text: Any) -> str:
    raw = unicodedata.normalize("NFKD", str(text or ""))
    ascii_text = "".join(ch for ch in raw if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", ascii_text.lower()).split())


def first_destination_city(destination: str | None) -> str:
    """Leading city of a destination string (e.g. 'Lisbon' from 'Lisbon & Porto')."""
    raw = str(destination or "").strip()
    if not raw:
        return ""
    head = re.split(r"\s*(?:&|,|/|\band\b|\bto\b)\s*", raw, maxsplit=1, flags=re.I)[0]
    return head.strip()


def return_city_constraint(destination: str | None, return_city: str | None) -> str:
    """Prompt clause pinning the last overnight stay to the flight-home city."""
    city = str(return_city or "").strip()
    if not city:
        return (
            "No separate return city was identified; end the trip in the final "
            "destination city, never at an earlier side base."
        )
    first = first_destination_city(destination)
    if _fold(first) == _fold(city):
        return (
            f"The trip starts and ends in {city}. End with a final stay in {city}, or "
            f"keep the last base within about 2 hours of {city}'s airport so the "
            "departure-day transfer is short."
        )
    return (
        f"The traveler flies home from {city}. If {city} is one of the trip's bases, "
        f"order the bases so the last overnight stay is in {city} and never place "
        f"another base after it. If {city} is not a base, end in the closest final "
        f"base and name the departure-day transfer to {city}'s airport."
    )


def hotel_matches_city(hotel: dict[str, Any], city: str | None) -> bool:
    """True when a stay's city or location names the given city."""
    target = _fold(city)
    if not target:
        return False
    for value in (hotel.get("city"), hotel.get("location")):
        folded = _fold(value)
        if folded and (target in folded or folded in target):
            return True
    return False


def final_overnight_city(hotel_data: list[dict[str, Any]] | None) -> str | None:
    """City of the last overnight base; None for single-city alternative lists."""
    stays = [hotel for hotel in (hotel_data or []) if hotel.get("nights")]
    if not stays:
        return None
    last = stays[-1]
    return str(last.get("city") or last.get("location") or "").strip() or None


def align_hotels_to_return_city(
    hotel_data: list[dict[str, Any]] | None,
    return_city: str | None,
) -> tuple[list[dict[str, Any]], bool]:
    """Move an existing return-city stay to the end when another base follows it.

    Only acts on multi-city stays where the return city is already one of the
    bases and is not the first base. Night counts are kept as emitted; only the
    visiting order changes.
    """
    hotels = list(hotel_data or [])
    if not return_city:
        return hotels, False
    stay_indices = [i for i, hotel in enumerate(hotels) if hotel.get("nights")]
    if len(stay_indices) < 2:
        return hotels, False
    last_index = stay_indices[-1]
    if hotel_matches_city(hotels[last_index], return_city):
        return hotels, False
    matches = [
        i for i in stay_indices if hotel_matches_city(hotels[i], return_city)
    ]
    if not matches:
        return hotels, False
    if matches[0] == stay_indices[0]:
        # Round trip that starts and ends in the same hub; the last base is a
        # side trip, so leave the route order alone.
        return hotels, False
    moved = hotels.pop(matches[-1])
    hotels.append(moved)
    return hotels, True


def return_logistics_ok(
    flight_data: dict[str, Any] | None,
    hotel_data: list[dict[str, Any]] | None,
) -> bool | None:
    """Check that multi-city stays end in the flight-home city when it is a base.

    Returns None when the return city is unknown or the stays are single-city.
    A return city that is the first base (round-trip hub) or is not one of the
    bases is allowed; the departure-day transfer handles those cases.
    """
    return_city = (flight_data or {}).get("return_city")
    if not return_city:
        return None
    stays = [hotel for hotel in (hotel_data or []) if hotel.get("nights")]
    if len(stays) < 2:
        return True
    if hotel_matches_city(stays[-1], return_city):
        return True
    if hotel_matches_city(stays[0], return_city):
        return True
    return not any(hotel_matches_city(hotel, return_city) for hotel in stays)

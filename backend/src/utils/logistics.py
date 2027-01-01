"""Deterministic route-logistics helpers for multi-city stays.

The router pins each trip's arrival city and flight-home city up front so
flights, hotels, and itinerary run in parallel with the same endpoints. These
helpers turn those endpoints into a prompt constraint, reorder stays if the
model still puts the wrong city first or last, and give tests/evals a
deterministic consistency check.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any


def _fold(text: Any) -> str:
    raw = unicodedata.normalize("NFKD", str(text or ""))
    ascii_text = "".join(ch for ch in raw if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", ascii_text.lower()).split())


# Public alias for consistent canonical place comparisons across agents.
fold_place = _fold

_SELF_DRIVE_RE = re.compile(
    r"\b(self[- ]drive|road[- ]trip|roadtrip|drive|driving|by car|car only|road only|rental car)\b",
    re.I,
)


def is_self_drive_request(*texts: str | None) -> bool:
    """True when the traveler's request asks for a self-drive / road trip."""
    joined = " ".join(str(text or "") for text in texts)
    return bool(_SELF_DRIVE_RE.search(joined))


def first_destination_city(destination: str | None) -> str:
    """Leading city of a destination string (e.g. the first city in 'City A & City B')."""
    raw = str(destination or "").strip()
    if not raw:
        return ""
    head = re.split(r"\s*(?:&|,|/|\band\b|\bto\b)\s*", raw, maxsplit=1, flags=re.I)[0]
    return head.strip()


def route_constraint(
    destination: str | None = None,
    *,
    arrival_city: str | None = None,
    return_city: str | None = None,
    self_drive_round_trip: bool = False,
) -> str:
    """Prompt clause pinning the first stay to the arrival city and the last to the flight-home city."""
    start = str(arrival_city or "").strip()
    end = str(return_city or "").strip()
    if not start and not end:
        start = first_destination_city(destination)
    if not start and not end:
        return (
            "Start the trip in the first destination city and end in the final destination "
            "city (the flight-home city); never finish at an earlier side base."
        )
    if self_drive_round_trip and (end or start):
        hub = end or start
        return (
            f"This is a self-drive round trip starting and ending at {hub}. Do not force a "
            f"hotel night in {hub} on arrival or departure, and do not force the first "
            "overnight stay at the first destination city when the drive from the hub is "
            "long; place overnight bases along the driving route, including intermediate "
            "stops so each driving day stays within a reasonable limit, and keep the final "
            f"overnight base close enough to {hub} for a realistic final-day drive home."
        )
    if start and end and _fold(start) == _fold(end):
        return (
            f"The trip starts and ends in {end}. Order the overnight bases so the first "
            f"stay is in {end} and the last base is either in {end} or within about 2 hours "
            f"of {end}'s airport, so the departure-day transfer is short."
        )
    if start and end:
        return (
            f"The trip starts in {start} and the traveler flies home from {end}. Order the "
            f"overnight bases so the first stay is in {start} and the last overnight stay is "
            f"in {end}; never place another base after {end}. If {end} is not one of the "
            f"bases, end in the closest final base and name the departure-day transfer to "
            f"{end}'s airport."
        )
    if start:
        return (
            f"The trip starts in {start}. End the final overnight base at the trip's last "
            "city (the flight-home city); never finish at an earlier side base or backtrack "
            "on departure day."
        )
    return (
        f"The traveler flies home from {end}. If {end} is one of the trip's bases, make "
        f"the last overnight stay {end}; otherwise end in the closest final base and name "
        f"the departure-day transfer to {end}'s airport."
    )


def _place_segment_matches(segment: str, target: str) -> bool:
    folded = _fold(segment)
    if not folded:
        return False
    # Exact segment match, or a qualified name such as "New York City" for
    # target "New York". Never match "York" inside "New York".
    return folded == target or folded.startswith(f"{target} ")


def hotel_matches_city(hotel: dict[str, Any], city: str | None) -> bool:
    """True when a stay's city or location names the given city."""
    target = _fold(city)
    if not target:
        return False
    explicit_city = str(hotel.get("city") or "").strip()
    if explicit_city:
        return _place_segment_matches(explicit_city, target)
    location = str(hotel.get("location") or "").strip()
    if not location:
        return False
    return any(
        _place_segment_matches(segment, target)
        for segment in re.split(r"[,/|]", location)
    )


def final_overnight_city(hotel_data: list[dict[str, Any]] | None) -> str | None:
    """City of the last overnight base; None for single-city alternative lists."""
    stays = [hotel for hotel in (hotel_data or []) if hotel.get("nights")]
    if not stays:
        return None
    last = stays[-1]
    return str(last.get("city") or last.get("location") or "").strip() or None


def align_hotels_to_route(
    hotel_data: list[dict[str, Any]] | None,
    *,
    arrival_city: str | None = None,
    return_city: str | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Order multi-city stays to start at the arrival city and end at the flight-home city.

    Only reorders when the named city is already one of the stays (matched by
    city or location); night counts stay as emitted. A round-trip hub (arrival
    city == return city) is never moved to the front; if it is already the first
    or last stay, the order is left alone so the hub can anchor the departure.
    """
    hotels = list(hotel_data or [])

    def _stay_indices() -> list[int]:
        return [i for i, hotel in enumerate(hotels) if hotel.get("nights")]

    stays = _stay_indices()
    if len(stays) < 2:
        return hotels, False
    reordered = False

    start = str(arrival_city or "").strip()
    end = str(return_city or "").strip()
    is_round_trip_hub = bool(start and end and _fold(start) == _fold(end))

    if start and not is_round_trip_hub and not hotel_matches_city(hotels[stays[0]], start):
        matches = [i for i in stays if hotel_matches_city(hotels[i], start)]
        if matches:
            moved = hotels.pop(matches[0])
            hotels.insert(stays[0], moved)
            reordered = True

    stays = _stay_indices()
    if end and not hotel_matches_city(hotels[stays[-1]], end):
        matches = [i for i in stays if hotel_matches_city(hotels[i], end)]
        if matches and matches[0] != stays[0]:
            # Skip round-trip hubs where the return city is already the first base.
            moved = hotels.pop(matches[-1])
            hotels.append(moved)
            reordered = True

    return hotels, reordered


def hotel_city_conflicts(
    hotel: dict[str, Any],
    base_cities: list[str],
) -> list[str]:
    """Other route bases named in a stay's name or location while assigned elsewhere.

    A stay assigned to one overnight base must not carry a hotel name or address
    from a different base on the same trip.
    """
    assigned = _fold(hotel.get("city"))
    if not assigned:
        return []
    text = _fold(f"{hotel.get('name') or ''} {hotel.get('location') or ''}")
    conflicts: list[str] = []
    seen: set[str] = set()
    for city in base_cities:
        folded = _fold(city)
        if not folded or folded == assigned or folded in seen:
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(folded)}(?![a-z0-9])", text):
            seen.add(folded)
            conflicts.append(str(city).strip())
    return conflicts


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
    # If the return city is one of the bases, it must be the final base.
    if any(hotel_matches_city(hotel, return_city) for hotel in stays):
        return False
    return True

"""Resolve a destination's lead photo from Wikipedia (no API key required).

Used for the landing-page postcards and for the destination hero on a trip
plan. Best effort: any failure returns ``None`` and the card falls back to its
paper/emoji placeholder.
"""

from __future__ import annotations

import asyncio
import re
from typing import TypedDict
from urllib.parse import quote, unquote

import requests

WIKI_API_URL = "https://en.wikipedia.org/w/api.php"
COMMONS_FILEPATH_URL = "https://commons.wikimedia.org/wiki/Special:FilePath/{filename}"
COMMONS_FILE_PAGE_URL = "https://commons.wikimedia.org/wiki/File:{filename}"
USER_AGENT = "RoamlyAI/1.0 (travel planner)"
REQUEST_TIMEOUT = 6
THUMBNAIL_WIDTH = 800
CREDIT = "Wikimedia Commons"

_THUMB_FILENAME = re.compile(r"^(?:\d+px-)(.+)$")

# Lead images are sometimes flags, maps, or logos. Those are technically the
# page image but make a destination look broken, so reject them.
_LOW_QUALITY_FILENAME = re.compile(
    r"(?:^|[_\-\s.])"
    r"(flag|coat[_\-\s]?of[_\-\s]?arms|map|logo|icon|emblem|crest|locator|seal[_\-\s]of)"
    r"(?:[_\-\s.]|$)",
    re.IGNORECASE,
)


class DestinationImage(TypedDict):
    """A resolved image plus the metadata the UI needs to attribute it."""

    url: str
    alt: str
    credit: str
    credit_url: str


# Successful and empty lookups are both cached so reloads and follow-ups do not
# re-hit Wikipedia. A ``None`` value is a negative cache entry.
_cache: dict[str, DestinationImage | None] = {}


def _primary_place(name: str) -> str:
    place = name.split(",")[0]
    place = place.split("&")[0]
    return place.strip()


def _source_filename(source: str) -> str:
    """Return the underlying file name for a thumbnail or original URL."""
    filename = source.split("?", 1)[0].rsplit("/", 1)[-1]
    match = _THUMB_FILENAME.match(filename)
    if match:
        filename = match.group(1)
    return unquote(filename)


def _stable_url(source: str) -> str:
    """Turn a thumbnail URL into one the thumbnail service reliably serves.

    Wikimedia only serves a subset of pre-rendered widths, so an arbitrary
    ``800px-`` thumbnail can 400. ``Special:FilePath`` resolves the file and
    generates a valid width, redirecting to a working thumbnail.
    """
    filename = _source_filename(source)
    return COMMONS_FILEPATH_URL.format(filename=quote(filename, safe="")) + f"?width={THUMBNAIL_WIDTH}"


def _file_page_url(source: str) -> str:
    """Return the Commons file page, used for attribution."""
    filename = _source_filename(source)
    return COMMONS_FILE_PAGE_URL.format(filename=quote(filename, safe=""))


def _is_low_quality(source: str) -> bool:
    filename = _source_filename(source)
    if filename.lower().endswith(".svg"):
        return True
    return bool(_LOW_QUALITY_FILENAME.search(filename))


def _fetch_sync(name: str) -> DestinationImage | None:
    place = _primary_place(name)
    if not place:
        return None

    response = requests.get(
        WIKI_API_URL,
        params={
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "titles": place,
            "redirects": 1,
            "prop": "pageimages",
            "piprop": "thumbnail",
            "pithumbsize": THUMBNAIL_WIDTH,
        },
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=REQUEST_TIMEOUT,
    )

    if response.status_code != 200:
        return None

    data = response.json()
    pages = (data.get("query") or {}).get("pages") or []
    if not pages:
        return None

    page = pages[0]
    source = (page.get("thumbnail") or {}).get("source")
    if not source:
        source = (page.get("original") or {}).get("source")
    if not source or _is_low_quality(source):
        return None

    title = str(page.get("title") or place).strip()
    return {
        "url": _stable_url(source),
        "alt": title,
        "credit": CREDIT,
        "credit_url": _file_page_url(source),
    }


async def fetch_destination_image_details(name: str) -> DestinationImage | None:
    """Return a destination's lead image and attribution, or None."""
    key = _primary_place(name).lower()
    if not key:
        return None
    if key in _cache:
        return _cache[key]

    try:
        image = await asyncio.to_thread(_fetch_sync, name)
    except Exception as exc:  # imagery must never break a request
        print(f"[Images] Lookup failed for '{name}': {exc}")
        return None

    _cache[key] = image
    return image


async def fetch_destination_image(name: str) -> str | None:
    """Return a landscape-ish lead image URL for a place, or None."""
    details = await fetch_destination_image_details(name)
    return details["url"] if details else None

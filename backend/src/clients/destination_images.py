"""Resolve a destination's lead photo from Wikipedia (no API key required).

Used for the landing-page postcards. Best effort: any failure returns ``None``
and the card falls back to its paper/emoji placeholder.
"""

from __future__ import annotations

import asyncio
import re
from urllib.parse import quote, unquote

import requests

WIKI_API_URL = "https://en.wikipedia.org/w/api.php"
COMMONS_FILEPATH_URL = "https://commons.wikimedia.org/wiki/Special:FilePath/{filename}"
USER_AGENT = "RoamlyAI/1.0 (travel planner)"
REQUEST_TIMEOUT = 6
THUMBNAIL_WIDTH = 800

_THUMB_FILENAME = re.compile(r"^(?:\d+px-)(.+)$")

# Successful lookups are cached so reloads do not re-hit Wikipedia.
_cache: dict[str, str] = {}


def _primary_place(name: str) -> str:
    place = name.split(",")[0]
    place = place.split("&")[0]
    return place.strip()


def _stable_url(source: str) -> str:
    """Turn a thumbnail URL into one the thumbnail service reliably serves.

    Wikimedia only serves a subset of pre-rendered widths, so an arbitrary
    ``800px-`` thumbnail can 400. ``Special:FilePath`` resolves the file and
    generates a valid width, redirecting to a working thumbnail.
    """
    filename = source.split("?", 1)[0].rsplit("/", 1)[-1]
    match = _THUMB_FILENAME.match(filename)
    if match:
        filename = match.group(1)
    return COMMONS_FILEPATH_URL.format(filename=quote(unquote(filename), safe="")) + f"?width={THUMBNAIL_WIDTH}"


def _fetch_sync(name: str) -> str | None:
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

    source = (pages[0].get("thumbnail") or {}).get("source")
    if not source:
        original = (pages[0].get("original") or {}).get("source")
        return _stable_url(original) if original else None
    return _stable_url(source)


async def fetch_destination_image(name: str) -> str | None:
    """Return a landscape-ish lead image URL for a place, or None."""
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

    if image:
        _cache[key] = image

    return image

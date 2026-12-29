"""Resolve a destination's lead photo from Wikipedia (no API key required).

Used for the landing-page postcards and for the destination hero on a trip
plan. Best effort: any failure returns ``None`` and the card falls back to its
paper/emoji placeholder.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import TypedDict
from urllib.parse import quote, unquote

import requests

WIKI_API_URL = "https://en.wikipedia.org/w/api.php"
COMMONS_FILEPATH_URL = "https://commons.wikimedia.org/wiki/Special:FilePath/{filename}"
COMMONS_FILE_PAGE_URL = "https://commons.wikimedia.org/wiki/File:{filename}"
USER_AGENT = "RoamlyAI/1.0 (travel planner)"
REQUEST_TIMEOUT = 5
OVERALL_TIMEOUT = 12
CACHE_TTL_SECONDS = 24 * 60 * 60
NEGATIVE_CACHE_TTL_SECONDS = 1.0
MAX_CACHE_ENTRIES = 512
MAX_SUBJECT_LENGTH = 120
MAX_CONCURRENT_LOOKUPS = 8
THUMBNAIL_WIDTH = 800
MIN_IMAGE_WIDTH = 320
CREDIT = "Wikimedia Commons"
ALLOWED_IMAGE_MIME = frozenset({"image/jpeg", "image/png", "image/webp"})

_THUMB_FILENAME = re.compile(r"^(?:\d+px-)(.+)$")
_WORD = re.compile(r"[a-z0-9]+")

# Wikipedia serves SVG thumbnails as "<name>.svg.png"; those files are vector
# graphics (flags, locator maps, icons) and Special:FilePath 404s on the
# double extension, so reject them too.
_SVG_DERIVED = re.compile(r"\.svg(?:\.(?:png|jpe?g|webp))?$", re.IGNORECASE)

# Lead images are sometimes flags, maps, or logos. Those are technically the
# page image but make a destination look broken, so reject them.
_LOW_QUALITY_FILENAME = re.compile(
    r"(?:^|[_\-\s.(])"
    r"(flag|coat[_\-\s]?of[_\-\s]?arms|map|logo|icon|emblem|crest|locator|marker|seal[_\-\s]of)"
    r"(?:[_\-\s.)]|$)",
    re.IGNORECASE,
)


class DestinationImage(TypedDict):
    """A resolved image plus the metadata the UI needs to attribute it."""

    url: str
    alt: str
    credit: str
    credit_url: str


# Successful lookups are cached so reloads and follow-ups do not re-hit
# Wikipedia. Empty/failed lookups are deliberately not cached: a transient
# timeout must not leave a destination without its hero until the next restart.
_cache: dict[str, tuple[float, DestinationImage]] = {}
_negative_cache: dict[str, float] = {}
_inflight: dict[str, asyncio.Task[DestinationImage | None]] = {}
_lookup_semaphore = asyncio.Semaphore(MAX_CONCURRENT_LOOKUPS)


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
    if _SVG_DERIVED.search(filename):
        return True
    return bool(_LOW_QUALITY_FILENAME.search(filename))


def _keywords(text: str) -> set[str]:
    return {word for word in _WORD.findall(text.lower()) if len(word) > 2}


def _wiki_get(params: dict) -> dict:
    """One Wikipedia query, with the JSON/UA boilerplate in one place."""
    try:
        response = requests.get(
            WIKI_API_URL,
            params={
                "action": "query",
                "format": "json",
                "formatversion": 2,
                "prop": "pageimages",
                "piprop": "thumbnail",
                "pithumbsize": THUMBNAIL_WIDTH,
                **params,
            },
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException:
        return {}

    if response.status_code != 200:
        return {}
    return response.json()


def _parse_images(page_title: str) -> list[str]:
    """Return the article's image file names in the order they are shown."""
    try:
        response = requests.get(
            WIKI_API_URL,
            params={
                "action": "parse",
                "format": "json",
                "formatversion": 2,
                "page": page_title,
                "prop": "images",
                "redirects": 1,
            },
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException:
        return []

    if response.status_code != 200:
        return []
    try:
        data = response.json()
    except ValueError:
        return []
    return [str(name) for name in (data.get("parse") or {}).get("images") or []]


def _page_image(page: dict, fallback_title: str) -> DestinationImage | None:
    source = (page.get("thumbnail") or {}).get("source")
    if not source:
        source = (page.get("original") or {}).get("source")
    if not source or _is_low_quality(source):
        return None

    return {
        "url": _stable_url(source),
        "alt": str(page.get("title") or fallback_title).strip(),
        "credit": CREDIT,
        "credit_url": _file_page_url(source),
    }


def _fallback_rank(width: int, height: int) -> int:
    """Prefer wide, high-resolution photos for the wide hero banner.

    0: landscape and at least THUMBNAIL_WIDTH wide
    1: smaller landscape
    2: square/portrait (or unknown dimensions) as a last resort
    """
    if width and height:
        if width > height:
            return 0 if width >= THUMBNAIL_WIDTH else 1
        return 2
    return 2


def _ranked_image(
    filename: str, details: dict, alt: str
) -> tuple[int, DestinationImage] | None:
    """Build a candidate image + layout rank, or None if it is unusable."""
    if _is_low_quality(filename):
        return None
    mime = str(details.get("mime") or "").lower()
    if mime and mime not in ALLOWED_IMAGE_MIME:
        return None
    try:
        width = int(details.get("width") or 0)
        height = int(details.get("height") or 0)
    except (TypeError, ValueError):
        width = height = 0
    if width and width < MIN_IMAGE_WIDTH:
        return None

    encoded = quote(filename, safe="")
    return (
        _fallback_rank(width, height),
        {
            "url": COMMONS_FILEPATH_URL.format(filename=encoded)
            + f"?width={THUMBNAIL_WIDTH}",
            "alt": alt,
            "credit": CREDIT,
            "credit_url": COMMONS_FILE_PAGE_URL.format(filename=encoded),
        },
    )


def _page_image_fallback(page_title: str) -> DestinationImage | None:
    """Find an acceptable Commons photo among a Wikipedia page's own images.

    Country pages often use a flag, emblem, or map as their lead image, which
    ``_page_image`` correctly rejects. Their article still contains real photos
    (cities, landscapes, landmarks); this fallback picks the best usable one,
    preferring landscape photos so the wide hero crops cleanly.
    """
    data = _wiki_get(
        {
            "titles": page_title,
            "redirects": 1,
            "generator": "images",
            "gimlimit": 100,
            "prop": "imageinfo",
            "iiprop": "size|mime",
        }
    )
    pages = (data.get("query") or {}).get("pages") or []
    if not pages:
        return None

    alt = str(page_title).strip()
    best: tuple[int, DestinationImage] | None = None

    for page in pages:
        file_title = str(page.get("title") or "")
        if not file_title.startswith("File:"):
            continue
        filename = file_title[len("File:") :].strip().replace(" ", "_")
        if not filename.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            continue

        details = (page.get("imageinfo") or [None])[0]
        details = details if isinstance(details, dict) else {}
        ranked = _ranked_image(filename, details, alt)
        if ranked is None:
            continue
        rank, image = ranked
        if best is not None and rank >= best[0]:
            continue
        best = (rank, image)

    return best[1] if best is not None else None


def _ordered_page_image(
    page_title: str, alt: str, limit: int = 20
) -> DestinationImage | None:
    """Pick the first usable landscape photo in the article's image order.

    ``pageimages`` is chosen by a MediaWiki extension, which can pass over the
    first photo of an infobox collage (for example a wide panorama can be
    skipped for a narrower photo). Walking the article's own image order keeps
    the hero aligned with what a reader sees first.
    """
    candidates: list[str] = []
    for raw in _parse_images(page_title):
        filename = raw.strip().replace(" ", "_")
        if not filename.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            continue
        if _is_low_quality(filename):
            continue
        candidates.append(filename)
        if len(candidates) >= limit:
            break
    if not candidates:
        return None

    data = _wiki_get(
        {
            "titles": "|".join(f"File:{name}" for name in candidates),
            "prop": "imageinfo",
            "iiprop": "size|mime",
        }
    )
    info: dict[str, dict] = {}
    for page in (data.get("query") or {}).get("pages") or []:
        file_title = str(page.get("title") or "")
        if not file_title.startswith("File:"):
            continue
        filename = file_title[len("File:") :].strip().replace(" ", "_")
        details = (page.get("imageinfo") or [None])[0]
        if isinstance(details, dict):
            info[filename] = details

    label = alt.strip() or str(page_title).strip()
    best: tuple[int, DestinationImage] | None = None
    # Iterate in article order; strictly better layout rank wins, so earlier
    # images win ties.
    for filename in candidates:
        details = info.get(filename)
        if not details:
            continue
        ranked = _ranked_image(filename, details, label)
        if ranked is None:
            continue
        rank, image = ranked
        if best is not None and rank >= best[0]:
            continue
        best = (rank, image)

    return best[1] if best is not None else None


def _resolve_page_image(page: dict, place: str) -> DestinationImage | None:
    title = str(page.get("title") or place)
    ordered = _ordered_page_image(title, place)
    if ordered:
        return ordered
    image = _page_image(page, place)
    if image:
        return image
    return _page_image_fallback(title)


def _fetch_sync(name: str) -> DestinationImage | None:
    full_name = " ".join(name.split())
    place = _primary_place(full_name)
    if not full_name or not place:
        return None

    # Try the full subject first so qualified places such as "Paris, Texas"
    # resolve to the right article instead of being reduced to "Paris".
    candidates = [full_name]
    if place.lower() != full_name.lower():
        candidates.append(place)

    for candidate in candidates:
        exact = _wiki_get({"titles": candidate, "redirects": 1})
        pages = (exact.get("query") or {}).get("pages") or []
        if pages:
            image = _resolve_page_image(pages[0], candidate)
            if image:
                return image

    # Topic queries (for example a landmark plus a city name) often do not
    # match a page title exactly. Fall back to the best search result, but only
    # when it shares a meaningful word with the request so we never illustrate
    # a dish with an unrelated place.
    search_term = place
    search = _wiki_get(
        {
            "generator": "search",
            "gsrsearch": search_term,
            "gsrnamespace": 0,
            "gsrlimit": 3,
        }
    )
    pages = (search.get("query") or {}).get("pages") or []
    wanted = _keywords(search_term)
    if not wanted:
        return None

    for page in pages:
        title = str(page.get("title") or "")
        if not (wanted & _keywords(title)):
            continue
        image = _resolve_page_image(page, search_term)
        if image:
            return image

    return None


async def fetch_destination_image_details(name: str) -> DestinationImage | None:
    """Return a destination's lead image and attribution, or None."""
    subject = " ".join((name or "").split())
    if not subject or len(subject) > MAX_SUBJECT_LENGTH:
        return None
    key = subject.lower()
    now = time.monotonic()
    cached = _cache.get(key)
    if cached is not None:
        cached_at, image = cached
        if now - cached_at < CACHE_TTL_SECONDS:
            return image
        _cache.pop(key, None)
    negative_until = _negative_cache.get(key)
    if negative_until is not None:
        if now < negative_until:
            return None
        _negative_cache.pop(key, None)

    task = _inflight.get(key)
    if task is None or task.done():
        async def lookup() -> DestinationImage | None:
            try:
                async with _lookup_semaphore:
                    return await asyncio.wait_for(
                        asyncio.to_thread(_fetch_sync, subject),
                        timeout=OVERALL_TIMEOUT,
                    )
            except Exception as exc:  # imagery must never break a request
                print(f"[Images] Lookup failed for '{subject}': {exc}")
                return None

        task = asyncio.create_task(lookup())
        _inflight[key] = task

        def _cleanup(done: asyncio.Task[DestinationImage | None], cache_key: str = key) -> None:
            if _inflight.get(cache_key) is done:
                _inflight.pop(cache_key, None)

        task.add_done_callback(_cleanup)

    try:
        image = await asyncio.shield(task)
    except Exception as exc:
        print(f"[Images] Lookup failed for '{subject}': {exc}")
        return None

    if image:
        _negative_cache.pop(key, None)
        _cache[key] = (time.monotonic(), image)
        while len(_cache) > MAX_CACHE_ENTRIES:
            _cache.pop(next(iter(_cache)))
    else:
        # Very short negative cache: stops rapid repeated misses while still
        # letting the UI's retry recover from a transient failure.
        _negative_cache[key] = time.monotonic() + NEGATIVE_CACHE_TTL_SECONDS
        while len(_negative_cache) > MAX_CACHE_ENTRIES:
            _negative_cache.pop(next(iter(_negative_cache)))
    return image

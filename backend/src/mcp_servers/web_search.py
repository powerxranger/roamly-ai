"""Remote Tavily MCP server over streamable HTTP.

The session is kept open for the life of the process so each search reuses the
MCP connection instead of paying a fresh session handshake per call.

Successful results are cached in the persistent search cache (SQLite locally,
Postgres in production) with a TTL so repeated queries - including evaluation
reruns - do not spend Tavily credits again. Pass ``cache_ttl_hours=...`` to
override the default TTL for a call or ``skip_cache=True`` to bypass it.
"""

import json

from src.config.settings import SEARCH_CACHE_TTL_HOURS
from src.db.search_cache import get_cached_search, set_cached_search
from src.mcp_servers.config import REMOTE_SERVERS, require_tools
from src.mcp_servers.persistent import PersistentMcpServer

SERVER_NAME = "tavily"
SEARCH_TOOL_NAME = "tavily_search"

_server = PersistentMcpServer(SERVER_NAME, REMOTE_SERVERS[SERVER_NAME])


def _payload_texts(result) -> list[str]:
    if isinstance(result, str):
        return [result]
    if isinstance(result, dict):
        if isinstance(result.get("text"), str):
            return [result["text"]]
        return [json.dumps(result)]
    if isinstance(result, (list, tuple)):
        texts: list[str] = []
        for item in result:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                texts.append(item["text"])
            elif hasattr(item, "text"):
                texts.append(str(item.text))
            elif isinstance(item, str):
                texts.append(item)
        return texts
    return []


def _clip_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"


def format_search_results(
    result,
    *,
    max_results: int = 4,
    max_content_chars: int = 700,
) -> str:
    """Return a compact text view of a Tavily payload for LLM prompts.

    Raw MCP payloads include long snippets and metadata; keeping the top few
    results with clipped content cuts input tokens without losing grounding.
    Plain-string payloads (tests, custom tools) pass through clipped.
    """
    payload = None
    for text in _payload_texts(result):
        try:
            parsed = json.loads(text)
        except Exception:
            continue
        if isinstance(parsed, dict) and ("results" in parsed or "answer" in parsed):
            payload = parsed
            break

    if not isinstance(payload, dict):
        plain = " ".join(t.strip() for t in _payload_texts(result) if t and t.strip())
        return _clip_text(plain, max_results * (max_content_chars + 200))

    lines: list[str] = []
    answer = payload.get("answer")
    if isinstance(answer, str) and answer.strip():
        lines.append(
            "Summary: " + _clip_text(" ".join(answer.split()), max_content_chars)
        )

    items = payload.get("results")
    if isinstance(items, list):
        for index, item in enumerate(items[:max_results], start=1):
            if not isinstance(item, dict):
                continue
            title = _clip_text(str(item.get("title") or "").strip(), 140)
            url = str(item.get("url") or "").strip()
            content = " ".join(str(item.get("content") or "").split())
            content = _clip_text(content, max_content_chars)
            block = f"{index}. {title}"
            if url:
                block += f" ({url})"
            if content:
                block += f"\n   {content}"
            lines.append(block)

    if not lines:
        plain = " ".join(t.strip() for t in _payload_texts(result) if t and t.strip())
        return _clip_text(plain, max_results * (max_content_chars + 200))
    return "\n".join(lines)


def _tavily_error_message(result) -> str | None:
    """Return an error message when Tavily answers with an error payload.

    When the plan quota is exhausted (or a search is rejected), the MCP tool
    returns a normal text payload such as
    ``{"error": "Search failed", "status": 432, ...}`` instead of raising.
    Treating that text as search results poisons downstream grounding, so
    callers get a real exception and can use their fallbacks.
    """
    for text in _payload_texts(result):
        stripped = text.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped)
        except Exception:
            parsed = None
        if isinstance(parsed, dict) and parsed.get("error"):
            status = parsed.get("status", "unknown")
            return f"{parsed.get('error')} (status {status})"
        lowered = stripped.lower()
        if "usage limit" in lowered or '"error":"search failed"' in lowered:
            return stripped[:200]
    return None


async def _get_search_tool():
    """Return the cached search tool, opening the persistent session once."""
    tools = await _server.get_tools()
    require_tools(SERVER_NAME, tools, SEARCH_TOOL_NAME)
    return tools[SEARCH_TOOL_NAME]


async def tavily_mcp_search(query: str, **options):
    """Search the web via Tavily MCP, using the persistent TTL cache."""
    cache_ttl = options.pop("cache_ttl_hours", None)
    skip_cache = bool(options.pop("skip_cache", False))
    ttl_hours = SEARCH_CACHE_TTL_HOURS if cache_ttl is None else float(cache_ttl)

    payload = {
        "query": query,
        **{key: value for key, value in options.items() if value is not None},
    }

    if not skip_cache and ttl_hours > 0:
        cached = await get_cached_search(query, payload)
        if cached is not None:
            print(f"[SearchCache] hit: {query[:90]}")
            return cached

    result = await _server.call(SEARCH_TOOL_NAME, payload)
    error = _tavily_error_message(result)
    if error:
        raise RuntimeError(f"Tavily search unavailable: {error}")

    if not skip_cache and ttl_hours > 0:
        await set_cached_search(query, payload, result, ttl_hours=ttl_hours)
    return result


async def close_search_tools() -> None:
    """Close the persistent Tavily session (called on application shutdown)."""
    await _server.close()

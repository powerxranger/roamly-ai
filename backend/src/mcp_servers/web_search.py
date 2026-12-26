"""Remote Tavily MCP server over streamable HTTP.

The session is kept open for the life of the process so each search reuses the
MCP connection instead of paying a fresh session handshake per call.
"""

import json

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
    """Search the web via Tavily MCP, forwarding optional tool settings."""
    payload = {
        "query": query,
        **{key: value for key, value in options.items() if value is not None},
    }
    result = await _server.call(SEARCH_TOOL_NAME, payload)
    error = _tavily_error_message(result)
    if error:
        raise RuntimeError(f"Tavily search unavailable: {error}")
    return result


async def close_search_tools() -> None:
    """Close the persistent Tavily session (called on application shutdown)."""
    await _server.close()

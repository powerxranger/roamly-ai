"""Remote Tavily MCP server over streamable HTTP.

The session is kept open for the life of the process so each search reuses the
MCP connection instead of paying a fresh session handshake per call.
"""

from src.mcp_servers.config import REMOTE_SERVERS, require_tools
from src.mcp_servers.persistent import PersistentMcpServer

SERVER_NAME = "tavily"
SEARCH_TOOL_NAME = "tavily_search"

_server = PersistentMcpServer(SERVER_NAME, REMOTE_SERVERS[SERVER_NAME])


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
    return await _server.call(SEARCH_TOOL_NAME, payload)


async def close_search_tools() -> None:
    """Close the persistent Tavily session (called on application shutdown)."""
    await _server.close()

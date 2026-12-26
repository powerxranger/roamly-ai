"""
MCP integration layer.

    config.py          server registry, split into REMOTE_SERVERS / LOCAL_SERVERS
    web_search.py      HTTP servers  - Tavily
    weather_tools.py   stdio servers - Weather
    weather_server.py  the local weather server we ship
    diagnostics.py     connectivity checks
"""

from src.mcp_servers.config import (
    LOCAL_SERVERS,
    MCP_SERVERS,
    REMOTE_SERVERS,
    get_client,
    load_tools,
)
from src.mcp_servers.diagnostics import check_servers, get_all_tools
from src.mcp_servers.weather_tools import (
    forecast_mcp_search,
    weather_mcp_search,
)
from src.mcp_servers.web_search import format_search_results, tavily_mcp_search

__all__ = [
    "LOCAL_SERVERS",
    "MCP_SERVERS",
    "REMOTE_SERVERS",
    "check_servers",
    "forecast_mcp_search",
    "format_search_results",
    "get_all_tools",
    "get_client",
    "load_tools",
    "tavily_mcp_search",
    "weather_mcp_search",
]

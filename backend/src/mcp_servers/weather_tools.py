"""Local weather MCP server, spawned once over stdio and kept connected."""

from src.mcp_servers.config import (
    LOCAL_SERVERS,
    WEATHER_SERVER_PATH,
    require_tools,
)
from src.mcp_servers.persistent import PersistentMcpServer

WEATHER_SERVER_NAME = "weather"

CURRENT_WEATHER_TOOL = "get_current_weather"
FORECAST_TOOL = "get_forecast"


# =========================
# Weather
# =========================

_weather_server = PersistentMcpServer(
    WEATHER_SERVER_NAME, LOCAL_SERVERS[WEATHER_SERVER_NAME]
)


async def _get_weather_tools() -> dict:
    if not WEATHER_SERVER_PATH.exists():
        raise FileNotFoundError(
            f"Weather MCP server file was not found: {WEATHER_SERVER_PATH}"
        )

    tools = await _weather_server.get_tools()
    require_tools(
        WEATHER_SERVER_NAME,
        tools,
        CURRENT_WEATHER_TOOL,
        FORECAST_TOOL,
    )
    return tools


async def weather_mcp_search(city: str):
    """Current conditions for the given city."""
    await _get_weather_tools()
    return await _weather_server.call(CURRENT_WEATHER_TOOL, {"city": city})


async def forecast_mcp_search(city: str):
    """Multi-day forecast for the given city from OpenWeather MCP."""
    await _get_weather_tools()
    return await _weather_server.call(FORECAST_TOOL, {"city": city})


async def close_weather_tools() -> None:
    """Close the persistent weather session (called on application shutdown)."""
    await _weather_server.close()

"""
MCP integration layer.

    config.py          server registry, split into REMOTE_SERVERS / LOCAL_SERVERS
    web_search.py      HTTP servers  - Tavily
    weather_tools.py   stdio servers - Weather
    weather_server.py  the local weather server we ship
    diagnostics.py     connectivity checks (python -m src.mcp_servers.diagnostics)
"""

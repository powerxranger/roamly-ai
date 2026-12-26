"""Eagerly initialize the runtime so the first request is not slow.

The first plan after a process start pays for Python client imports, LangGraph
compilation, and MCP tool discovery. Doing that work during startup keeps that
latency out of the first user request. Every step is best effort: a failure
here only means the first request will initialize lazily as before.
"""

from __future__ import annotations

import asyncio
import time


def _warm_graph_and_llm_clients() -> None:
    from src.clients.llm import warm_llm_clients
    from src.graph.workflow import get_travel_graph

    get_travel_graph()
    warm_llm_clients()


async def _warm_tavily_tools() -> None:
    try:
        from src.mcp_servers.web_search import _get_search_tool

        await asyncio.wait_for(_get_search_tool(), timeout=10)
    except Exception as exc:  # warm-up must never block startup
        print(f"[Warmup] Tavily tool discovery skipped: {exc}")


async def _warm_weather_tools() -> None:
    try:
        from src.mcp_servers.weather_tools import _get_weather_tools

        await asyncio.wait_for(_get_weather_tools(), timeout=10)
    except Exception as exc:  # warm-up must never block startup
        print(f"[Warmup] Weather tool discovery skipped: {exc}")


async def _warm_search_cache() -> None:
    try:
        from src.db.search_cache import init_search_cache

        await asyncio.wait_for(init_search_cache(), timeout=10)
    except Exception as exc:  # warm-up must never block startup
        print(f"[Warmup] Search cache init skipped: {exc}")


async def warm_runtime() -> None:
    """Build cached clients, graph, and MCP tool handles in parallel."""
    started = time.perf_counter()
    results = await asyncio.gather(
        asyncio.to_thread(_warm_graph_and_llm_clients),
        _warm_tavily_tools(),
        _warm_weather_tools(),
        _warm_search_cache(),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, Exception):
            print(f"[Warmup] Step skipped: {result}")
    print(f"[Warmup] Runtime ready in {time.perf_counter() - started:.2f}s")


async def close_runtime() -> None:
    """Close persistent MCP sessions at application shutdown."""
    try:
        from src.mcp_servers.web_search import close_search_tools

        await close_search_tools()
    except Exception as exc:
        print(f"[Warmup] Tavily session close skipped: {exc}")
    try:
        from src.mcp_servers.weather_tools import close_weather_tools

        await close_weather_tools()
    except Exception as exc:
        print(f"[Warmup] Weather session close skipped: {exc}")
    try:
        from src.db.search_cache import close_search_cache

        await close_search_cache()
    except Exception as exc:
        print(f"[Warmup] Search cache close skipped: {exc}")

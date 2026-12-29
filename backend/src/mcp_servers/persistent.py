"""Reusable MCP client sessions.

The adapter's default ``get_tools`` creates a new MCP session for every tool
call, which adds several seconds of handshake/startup overhead per search or
weather lookup. Keeping one initialized session open per server lets calls
reuse the connection.
"""

from __future__ import annotations

import asyncio
from typing import Any

from langchain_mcp_adapters.sessions import create_session
from langchain_mcp_adapters.tools import load_mcp_tools


class PersistentMcpServer:
    """One lazily-opened MCP session shared by all calls to a server."""

    def __init__(self, server_name: str, connection: dict[str, Any]) -> None:
        self.server_name = server_name
        self.connection = connection
        self._lock = asyncio.Lock()
        self._session_cm: Any | None = None
        self._session: Any | None = None
        self._tools: dict[str, Any] | None = None
        self._active_calls = 0
        self._idle = asyncio.Event()
        self._idle.set()

    async def get_tools(self) -> dict[str, Any]:
        if self._tools is not None:
            return self._tools

        async with self._lock:
            if self._tools is not None:
                return self._tools

            session_cm = create_session(self.connection)
            try:
                session = await session_cm.__aenter__()
                await session.initialize()
                tool_list = await load_mcp_tools(session)
            except BaseException:
                try:
                    await session_cm.__aexit__(None, None, None)
                except Exception:
                    pass
                raise

            self._session_cm = session_cm
            self._session = session
            self._tools = {tool.name: tool for tool in tool_list}
            return self._tools

    async def _begin_call(self) -> None:
        self._active_calls += 1
        self._idle.clear()

    async def _end_call(self) -> None:
        self._active_calls = max(self._active_calls - 1, 0)
        if self._active_calls == 0:
            self._idle.set()

    async def call(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        """Invoke a tool, reconnecting once if the persistent session dropped.

        If one call fails, its session reset waits for sibling calls sharing the
        session to finish so a transient tool error cannot close their session
        mid-flight.
        """
        for attempt in (0, 1):
            tools = await self.get_tools()
            tool = tools.get(tool_name)
            if tool is None:
                raise KeyError(
                    f"Missing {self.server_name} MCP tool: {tool_name}. "
                    f"Available tools: {', '.join(sorted(tools)) or 'none'}"
                )
            failed = False
            await self._begin_call()
            try:
                return await tool.ainvoke(arguments)
            except Exception:
                if attempt == 1:
                    raise
                failed = True
            finally:
                await self._end_call()
            if failed:
                await self._idle.wait()
                await self.reset()

    async def reset(self) -> None:
        """Close and forget the current session so the next call reconnects."""
        async with self._lock:
            session_cm, self._session_cm = self._session_cm, None
            self._session = None
            self._tools = None
            if session_cm is not None:
                try:
                    await session_cm.__aexit__(None, None, None)
                except Exception:
                    pass

    async def close(self) -> None:
        await self.reset()

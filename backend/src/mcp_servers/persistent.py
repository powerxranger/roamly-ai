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

from src.config.settings import MCP_INIT_TIMEOUT, MCP_TOOL_TIMEOUT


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
        self._generation = 0
        self._needs_reset = False
        self._idle = asyncio.Event()
        self._idle.set()

    async def _close_session_locked(self) -> None:
        session_cm, self._session_cm = self._session_cm, None
        self._session = None
        self._tools = None
        self._generation += 1
        if session_cm is not None:
            try:
                await session_cm.__aexit__(None, None, None)
            except Exception:
                pass

    async def _ensure_tools_locked(self) -> dict[str, Any]:
        if self._tools is not None:
            return self._tools
        session_cm = create_session(self.connection)
        try:
            session = await asyncio.wait_for(
                session_cm.__aenter__(), timeout=MCP_INIT_TIMEOUT
            )
            await asyncio.wait_for(session.initialize(), timeout=MCP_INIT_TIMEOUT)
            tool_list = await asyncio.wait_for(
                load_mcp_tools(session), timeout=MCP_INIT_TIMEOUT
            )
        except BaseException:
            try:
                await session_cm.__aexit__(None, None, None)
            except Exception:
                pass
            raise
        self._session_cm = session_cm
        self._session = session
        self._tools = {tool.name: tool for tool in tool_list}
        self._generation += 1
        return self._tools

    async def get_tools(self) -> dict[str, Any]:
        if self._tools is not None:
            return self._tools
        async with self._lock:
            return await self._ensure_tools_locked()

    async def _mark_reset(self, generation: int) -> None:
        async with self._lock:
            if self._generation == generation:
                self._needs_reset = True

    async def _acquire_tool(self, tool_name: str) -> tuple[Any, int]:
        while True:
            async with self._lock:
                wait_for_idle = False
                if self._needs_reset:
                    if self._active_calls == 0:
                        await self._close_session_locked()
                        self._needs_reset = False
                    else:
                        # Let active siblings finish; never hand new callers a
                        # session that is scheduled for reset.
                        wait_for_idle = True
                tools = None if wait_for_idle else await self._ensure_tools_locked()
                if not wait_for_idle and tools is not None:
                    tool = tools.get(tool_name)
                    if tool is None:
                        raise KeyError(
                            f"Missing {self.server_name} MCP tool: {tool_name}. "
                            f"Available tools: {', '.join(sorted(tools)) or 'none'}"
                        )
                    self._active_calls += 1
                    self._idle.clear()
                    return tool, self._generation
            # The lock is released before waiting so the active call can finish.
            await self._idle.wait()

    async def _end_call(self) -> None:
        async with self._lock:
            self._active_calls = max(self._active_calls - 1, 0)
            if self._active_calls == 0:
                self._idle.set()

    async def call(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        """Invoke a tool with a deadline and one reconnect retry."""
        for attempt in (0, 1):
            tool, generation = await self._acquire_tool(tool_name)
            try:
                return await asyncio.wait_for(
                    tool.ainvoke(arguments), timeout=MCP_TOOL_TIMEOUT
                )
            except asyncio.CancelledError:
                await self._mark_reset(generation)
                raise
            except Exception:
                await self._mark_reset(generation)
                if attempt == 1:
                    raise
            finally:
                await self._end_call()

    async def reset(self) -> None:
        """Close and forget the current session so the next call reconnects."""
        async with self._lock:
            self._needs_reset = False
            await self._close_session_locked()

    async def close(self) -> None:
        await self.reset()

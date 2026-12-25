"""Tests for reusable persistent MCP sessions."""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.mcp_servers.persistent import PersistentMcpServer


class _FakeSessionCM:
    def __init__(self):
        self.session = MagicMock()
        self.session.initialize = AsyncMock()
        self.entered = 0
        self.exited = 0

    async def __aenter__(self):
        self.entered += 1
        return self.session

    async def __aexit__(self, *args):
        self.exited += 1
        return False


class PersistentMcpServerTests(unittest.TestCase):
    def test_reuses_one_session_for_multiple_calls(self):
        cm = _FakeSessionCM()
        tool = MagicMock()
        tool.name = "search"
        tool.ainvoke = AsyncMock(side_effect=["a", "b"])

        with patch(
            "src.mcp_servers.persistent.create_session", return_value=cm
        ) as create_session, patch(
            "src.mcp_servers.persistent.load_mcp_tools",
            new=AsyncMock(return_value=[tool]),
        ) as load_tools:
            server = PersistentMcpServer("demo", {"transport": "stdio"})

            async def run():
                first = await server.call("search", {"query": "a"})
                second = await server.call("search", {"query": "b"})
                await server.close()
                return first, second

            first, second = asyncio.run(run())

        self.assertEqual((first, second), ("a", "b"))
        self.assertEqual(create_session.call_count, 1)
        self.assertEqual(cm.entered, 1)
        self.assertEqual(cm.exited, 1)
        self.assertEqual(load_tools.await_count, 1)
        self.assertEqual(tool.ainvoke.await_count, 2)
        self.assertEqual(
            [call.args[0] for call in tool.ainvoke.call_args_list],
            [{"query": "a"}, {"query": "b"}],
        )

    def test_resets_and_retries_once_when_a_call_fails(self):
        cm1 = _FakeSessionCM()
        cm2 = _FakeSessionCM()
        tool1 = MagicMock()
        tool1.name = "search"
        tool1.ainvoke = AsyncMock(side_effect=RuntimeError("session dropped"))
        tool2 = MagicMock()
        tool2.name = "search"
        tool2.ainvoke = AsyncMock(return_value="ok")

        with patch(
            "src.mcp_servers.persistent.create_session", side_effect=[cm1, cm2]
        ) as create_session, patch(
            "src.mcp_servers.persistent.load_mcp_tools",
            side_effect=[[tool1], [tool2]],
        ):
            server = PersistentMcpServer("demo", {"transport": "stdio"})

            async def run():
                result = await server.call("search", {"query": "a"})
                await server.close()
                return result

            result = asyncio.run(run())

        self.assertEqual(result, "ok")
        self.assertEqual(create_session.call_count, 2)
        self.assertEqual(cm1.entered, 1)
        self.assertEqual(cm1.exited, 1)
        self.assertEqual(cm2.entered, 1)
        self.assertEqual(cm2.exited, 1)
        self.assertEqual(tool1.ainvoke.await_count, 1)
        self.assertEqual(tool2.ainvoke.await_count, 1)

    def test_missing_tool_lists_available_tools(self):
        cm = _FakeSessionCM()
        tool = MagicMock()
        tool.name = "other"
        server = PersistentMcpServer("demo", {"transport": "stdio"})

        with patch(
            "src.mcp_servers.persistent.create_session", return_value=cm
        ), patch(
            "src.mcp_servers.persistent.load_mcp_tools",
            new=AsyncMock(return_value=[tool]),
        ):
            with self.assertRaises(KeyError) as ctx:
                asyncio.run(server.call("missing", {}))
        self.assertIn("other", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()

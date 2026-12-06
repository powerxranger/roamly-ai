"""Tests for durable conversation persistence (Phase 1a).

The app must keep LangGraph thread state across a process restart. These tests
exercise the checkpointer directly with a tiny graph so they never call an LLM.
"""

import operator
import tempfile
import unittest
from pathlib import Path
from typing import Annotated, TypedDict

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from src.clients import checkpointer as cp


class _State(TypedDict, total=False):
    value: int
    messages: Annotated[list, operator.add]


def _increment(state: _State) -> dict:
    return {
        "value": state.get("value", 0) + 1,
        "messages": [HumanMessage(content="tick")],
    }


def _build_graph(checkpointer):
    graph = StateGraph(_State)
    graph.add_node("increment", _increment)
    graph.add_edge(START, "increment")
    graph.add_edge("increment", END)
    return graph.compile(checkpointer=checkpointer)


class PersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        await cp.close_checkpointer()

    async def test_thread_state_survives_reconnect(self):
        """A thread written before a restart is readable after reopening the file."""
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "checkpoints.sqlite")
            config = {"configurable": {"thread_id": "persist-test"}}

            try:
                await cp.init_checkpointer(db_path)
                self.assertTrue(cp.is_durable())
                self.assertEqual(cp.get_checkpointer_backend(), "sqlite")

                graph = _build_graph(cp.get_checkpointer())
                await graph.ainvoke({"value": 41, "messages": []}, config=config)

                # Simulate a process restart: drop the connections, reopen the file.
                await cp.close_checkpointer()
                self.assertFalse(cp.is_durable())
                self.assertEqual(cp.get_checkpointer_backend(), "memory")

                await cp.init_checkpointer(db_path)
                reopened = _build_graph(cp.get_checkpointer())
                snapshot = await reopened.aget_state(config)

                self.assertEqual(snapshot.values["value"], 42)
                self.assertEqual(len(snapshot.values["messages"]), 1)
                self.assertEqual(snapshot.values["messages"][0].content, "tick")
            finally:
                # Windows cannot delete the temp file while aiosqlite holds it.
                await cp.close_checkpointer()

    async def test_falls_back_to_memory_before_startup(self):
        """Importing the graph without a database must still work."""
        await cp.close_checkpointer()

        self.assertIsInstance(cp.get_checkpointer(), MemorySaver)
        self.assertFalse(cp.is_durable())

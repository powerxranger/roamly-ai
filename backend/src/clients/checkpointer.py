"""Durable checkpoint storage for LangGraph conversation threads.

The previous implementation used ``MemorySaver``, so every restart (or a second
worker process) silently lost every thread. This module opens a real SQLite
store instead, which keeps conversations and follow-up state across restarts.

The accessor is deliberately narrow (``init_checkpointer``,
``get_checkpointer``, ``close_checkpointer``) so a Postgres saver can be
dropped in later without touching the graph or the API layer. Until the
durable store has been initialised - during tests, or before application
startup - ``get_checkpointer`` falls back to an in-memory saver so importing
the graph never requires a database.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import aiosqlite
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from src.config.settings import CHECKPOINT_DB_PATH

_durable_saver: AsyncSqliteSaver | None = None
_connection: aiosqlite.Connection | None = None


@lru_cache(maxsize=1)
def _memory_saver() -> MemorySaver:
    """In-process fallback used before startup and by the test suite."""
    return MemorySaver()


async def init_checkpointer(db_path: str | None = None) -> BaseCheckpointSaver:
    """Open the durable checkpoint store, creating its parent directory.

    ``db_path`` is overridable so tests can point at a temporary file. The
    saver creates its own schema lazily on first use, so there is no migration
    step to run.
    """
    global _durable_saver, _connection

    if _durable_saver is not None:
        return _durable_saver

    path = Path(db_path or CHECKPOINT_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)

    _connection = await aiosqlite.connect(str(path))
    _durable_saver = AsyncSqliteSaver(_connection)

    print(f"[Checkpointer] Using durable SQLite store at {path}")

    return _durable_saver


async def close_checkpointer() -> None:
    """Flush and close the durable store (called on application shutdown)."""
    global _durable_saver, _connection

    if _connection is not None:
        await _connection.close()

    _connection = None
    _durable_saver = None


def get_checkpointer() -> BaseCheckpointSaver:
    """Return the active saver, or the in-memory fallback before startup."""
    return _durable_saver or _memory_saver()


def is_durable() -> bool:
    """True once the persistent store has been initialised."""
    return _durable_saver is not None

"""Durable checkpoint storage for LangGraph conversation threads.

SQLite keeps local development zero-config. When ``DATABASE_URL`` is set,
threads are stored in Postgres instead so they survive redeploys and can be
shared by more than one process.

The accessor is deliberately narrow (``init_checkpointer``,
``get_checkpointer``, ``close_checkpointer``) so the graph and API layer never
need to know which engine is active. Until the durable store has been
initialised - during tests, or before application startup -
``get_checkpointer`` falls back to an in-memory saver so importing the graph
never requires a database.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import aiosqlite
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from src.config.settings import CHECKPOINT_DB_PATH, DATABASE_URL
from src.db.connection import normalise_dsn

_durable_saver: BaseCheckpointSaver | None = None
_connection: aiosqlite.Connection | None = None
_pg_pool: Any | None = None


@lru_cache(maxsize=1)
def _memory_saver() -> MemorySaver:
    """In-process fallback used before startup and by the test suite."""
    return MemorySaver()


async def _init_postgres(dsn: str) -> BaseCheckpointSaver:
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import AsyncConnectionPool

    pool = AsyncConnectionPool(
        conninfo=normalise_dsn(dsn),
        open=False,
        min_size=1,
        max_size=5,
        timeout=10,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
        },
    )

    global _pg_pool

    try:
        await pool.open()
        saver = AsyncPostgresSaver(pool)
        await saver.setup()
    except Exception:
        await pool.close()
        raise

    _pg_pool = pool
    print("[Checkpointer] Using Postgres checkpoint store")
    return saver


async def init_checkpointer(
    db_path: str | None = None,
    dsn: str | None = None,
) -> BaseCheckpointSaver:
    """Open the durable checkpoint store.

    ``db_path`` forces SQLite for tests. With neither argument,
    ``DATABASE_URL`` selects Postgres; otherwise SQLite is used. A broken
    Postgres configuration logs and falls back to SQLite for availability.
    """
    global _durable_saver, _connection

    if _durable_saver is not None:
        return _durable_saver

    target = dsn or (DATABASE_URL if db_path is None else None)

    if target:
        try:
            _durable_saver = await _init_postgres(target)
            return _durable_saver
        except Exception as exc:
            if dsn:
                raise
            print(
                f"[Checkpointer] Postgres unavailable ({exc}); "
                "falling back to SQLite."
            )

    path = Path(db_path or CHECKPOINT_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)

    _connection = await aiosqlite.connect(str(path))
    _durable_saver = AsyncSqliteSaver(_connection)

    print(f"[Checkpointer] Using durable SQLite store at {path}")

    return _durable_saver


async def close_checkpointer() -> None:
    """Flush and close the durable store (called on application shutdown)."""
    global _durable_saver, _connection, _pg_pool

    pool, _pg_pool = _pg_pool, None
    connection, _connection = _connection, None
    _durable_saver = None
    try:
        if pool is not None:
            await pool.close()
    finally:
        try:
            if connection is not None:
                await connection.close()
        except Exception:
            pass


def get_checkpointer() -> BaseCheckpointSaver:
    """Return the active saver, or the in-memory fallback before startup."""
    return _durable_saver or _memory_saver()


def is_durable() -> bool:
    """True once the persistent store has been initialised."""
    return _durable_saver is not None


def get_checkpointer_backend() -> str:
    """Active checkpoint engine for health and diagnostics."""
    if _pg_pool is not None:
        return "postgres"
    if _connection is not None:
        return "sqlite"
    return "memory"


async def ping_checkpointer() -> bool:
    """Round-trip a trivial query against the active checkpoint store."""
    if _pg_pool is not None:
        try:
            async with _pg_pool.connection() as conn:
                cursor = await conn.execute("SELECT 1")
                await cursor.fetchone()
                await cursor.close()
            return True
        except Exception as exc:
            print(f"[Checkpointer] Health ping failed: {exc}")
            return False

    if _connection is not None:
        try:
            cursor = await _connection.execute("SELECT 1")
            await cursor.fetchone()
            await cursor.close()
            # Do not roll back here: this connection is shared with
            # AsyncSqliteSaver, and a rollback can discard an uncommitted
            # checkpoint write racing with the health probe.
            return True
        except Exception as exc:
            print(f"[Checkpointer] Health ping failed: {exc}")
            return False

    return False

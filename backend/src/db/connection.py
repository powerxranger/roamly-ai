"""Small database adapter for the trip history store.

SQLite is the zero-config local backend. Postgres is used in production when
``DATABASE_URL`` is set. The trip repository only needs a tiny surface:
``execute``, ``executescript``, ``commit`` and ``close``. Keeping that surface
small lets the same repository code serve both engines.
"""

from __future__ import annotations

import inspect
import time
from typing import Any, Iterable

import aiosqlite

from src.config.settings import DATABASE_URL

IDLE_PING_SECONDS = 60


def normalise_dsn(dsn: str) -> str:
    """Psycopg expects ``postgresql://``; some hosts hand out ``postgres://``."""
    if dsn.startswith("postgres://"):
        return "postgresql://" + dsn[len("postgres://") :]
    return dsn


class StoreCursor:
    """Uniform cursor wrapper for aiosqlite and psycopg."""

    def __init__(self, cursor: Any) -> None:
        self._cursor = cursor

    async def fetchone(self) -> Any:
        return await self._cursor.fetchone()

    async def fetchall(self) -> list[Any]:
        return await self._cursor.fetchall()

    @property
    def rowcount(self) -> int:
        return int(getattr(self._cursor, "rowcount", 0) or 0)

    async def close(self) -> None:
        result = self._cursor.close()
        if inspect.isawaitable(result):
            await result


class StoreConnection:
    """Thin connection wrapper with a shared SQL dialect."""

    def __init__(
        self,
        connection: Any,
        dialect: str,
        dsn: str | None = None,
    ) -> None:
        self._connection = connection
        self._dialect = dialect
        self._dsn = dsn
        self._last_used = time.monotonic()

    @property
    def dialect(self) -> str:
        return self._dialect

    async def _reconnect(self) -> None:
        from psycopg import AsyncConnection
        from psycopg.rows import dict_row

        try:
            await self._connection.close()
        except Exception:
            pass

        self._connection = await AsyncConnection.connect(
            self._dsn or "",
            row_factory=dict_row,
            autocommit=False,
            prepare_threshold=0,
            connect_timeout=5,
        )
        self._last_used = time.monotonic()

    async def _ensure_connected(self) -> None:
        """Reconnect after Neon/PgBouncer closes an idle connection.

        A server-side close is not always reflected in ``closed`` until the
        next query, so ping after a long idle window before using the
        connection for real work.
        """
        if self._dialect != "postgres" or not self._dsn:
            return

        if getattr(self._connection, "closed", False):
            await self._reconnect()
            return

        if time.monotonic() - self._last_used < IDLE_PING_SECONDS:
            return

        try:
            cursor = await self._connection.execute("SELECT 1")
            await cursor.close()
            # The probe runs with autocommit disabled; end its transaction so
            # the shared connection never sits idle in transaction.
            await self._connection.rollback()
        except Exception:
            await self._reconnect()
        self._last_used = time.monotonic()

    async def execute(
        self, sql: str, params: Iterable[Any] = ()
    ) -> StoreCursor:
        await self._ensure_connected()

        statement = sql
        if self._dialect == "postgres":
            # Repository queries use the portable qmark placeholder style.
            statement = statement.replace("?", "%s")

        cursor = await self._connection.execute(statement, tuple(params))
        self._last_used = time.monotonic()
        return StoreCursor(cursor)

    async def executescript(self, script: str) -> None:
        await self._ensure_connected()

        if self._dialect == "postgres":
            for statement in script.split(";"):
                if statement.strip():
                    await self._connection.execute(statement)
            self._last_used = time.monotonic()
            return

        await self._connection.executescript(script)

    async def commit(self) -> None:
        await self._connection.commit()
        self._last_used = time.monotonic()

    async def rollback(self) -> None:
        await self._connection.rollback()
        self._last_used = time.monotonic()

    async def close(self) -> None:
        await self._connection.close()


async def connect_sqlite(path: str) -> StoreConnection:
    connection = await aiosqlite.connect(path)
    connection.row_factory = aiosqlite.Row
    cursor = await connection.execute("PRAGMA journal_mode=WAL")
    await cursor.close()
    cursor = await connection.execute("PRAGMA busy_timeout=5000")
    await cursor.close()
    return StoreConnection(connection, "sqlite")


async def connect_postgres(dsn: str | None = None) -> StoreConnection:
    # Imported lazily so SQLite-only development and tests do not need psycopg.
    from psycopg import AsyncConnection
    from psycopg.rows import dict_row

    resolved = normalise_dsn(dsn or DATABASE_URL or "")
    connection = await AsyncConnection.connect(
        resolved,
        row_factory=dict_row,
        autocommit=False,
        # PgBouncer transaction pooling (Neon's pooled URL) cannot use server-
        # side prepared statements across transactions.
        prepare_threshold=0,
        connect_timeout=5,
    )
    return StoreConnection(connection, "postgres", dsn=resolved)

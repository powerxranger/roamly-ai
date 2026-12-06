"""Small database adapter for the trip history store.

SQLite is the zero-config local backend. Postgres is used in production when
``DATABASE_URL`` is set. The trip repository only needs a tiny surface:
``execute``, ``executescript``, ``commit`` and ``close``. Keeping that surface
small lets the same repository code serve both engines.
"""

from __future__ import annotations

import inspect
from typing import Any, Iterable

import aiosqlite

from src.config.settings import DATABASE_URL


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

    def __init__(self, connection: Any, dialect: str) -> None:
        self._connection = connection
        self._dialect = dialect

    @property
    def dialect(self) -> str:
        return self._dialect

    async def execute(
        self, sql: str, params: Iterable[Any] = ()
    ) -> StoreCursor:
        statement = sql
        if self._dialect == "postgres":
            # Repository queries use the portable qmark placeholder style.
            statement = statement.replace("?", "%s")

        cursor = await self._connection.execute(statement, tuple(params))
        return StoreCursor(cursor)

    async def executescript(self, script: str) -> None:
        if self._dialect == "postgres":
            for statement in script.split(";"):
                if statement.strip():
                    await self._connection.execute(statement)
            return

        await self._connection.executescript(script)

    async def commit(self) -> None:
        await self._connection.commit()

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

    connection = await AsyncConnection.connect(
        normalise_dsn(dsn or DATABASE_URL or ""),
        row_factory=dict_row,
        autocommit=False,
        # PgBouncer transaction pooling (Neon's pooled URL) cannot use server-
        # side prepared statements across transactions.
        prepare_threshold=0,
    )
    return StoreConnection(connection, "postgres")

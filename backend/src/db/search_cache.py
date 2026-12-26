"""Persistent TTL cache for live web-search results.

Tavily credits are the scarcest resource in a plan run (about five searches per
trip), and identical or near-identical queries repeat across users and across
evaluation reruns. This module stores successful search payloads in SQLite
(local development) or the existing Postgres database (production) and serves
them until their TTL expires. Error payloads are never cached, and cache
failures never break a search; the caller simply reaches Tavily as before.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from pathlib import Path
from typing import Any

from src.config.settings import (
    DATABASE_URL,
    ESSENTIALS_CACHE_TTL_HOURS,
    SEARCH_CACHE_DB_PATH,
    SEARCH_CACHE_TTL_HOURS,
)
from src.db.connection import StoreConnection, connect_postgres, connect_sqlite

_SCHEMA = """
CREATE TABLE IF NOT EXISTS search_cache (
    cache_key TEXT PRIMARY KEY,
    query TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_search_cache_expires_at ON search_cache (expires_at);

CREATE TABLE IF NOT EXISTS essentials_cache (
    cache_key TEXT PRIMARY KEY,
    destination TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_essentials_cache_expires_at ON essentials_cache (expires_at);
"""

_connection: StoreConnection | None = None
_lock: asyncio.Lock | None = None
_auto_attempted = False


def _get_lock() -> asyncio.Lock:
    global _lock
    if _lock is None:
        _lock = asyncio.Lock()
    return _lock


async def init_search_cache(
    db_path: str | None = None,
    dsn: str | None = None,
) -> StoreConnection | None:
    """Open the cache store. Explicit paths/dsn are intended for tests."""
    global _connection, _lock, _auto_attempted

    if _connection is not None:
        try:
            await _connection.close()
        except Exception:
            pass
        _connection = None

    _auto_attempted = True
    target = dsn or (DATABASE_URL if db_path is None else None)
    conn: StoreConnection | None = None
    try:
        if target:
            conn = await connect_postgres(target)
        else:
            path = Path(db_path or SEARCH_CACHE_DB_PATH)
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = await connect_sqlite(str(path))
        await conn.executescript(_SCHEMA)
        await conn.commit()
    except Exception as exc:
        print(f"[SearchCache] Disabled: {exc}")
        if conn is not None:
            try:
                await conn.close()
            except Exception:
                pass
        return None

    try:
        count = await _unexpired_count(conn, "search_cache")
        essentials_count = await _unexpired_count(conn, "essentials_cache")
        await conn.commit()
    except Exception:
        count = 0
        essentials_count = 0
    _connection = conn
    _lock = asyncio.Lock()
    print(
        f"[SearchCache] Ready ({conn.dialect}, {count} search, "
        f"{essentials_count} essentials entries)"
    )
    return _connection


async def close_search_cache() -> None:
    """Close the cache store and reset module state (used on shutdown/tests)."""
    global _connection, _lock, _auto_attempted

    if _connection is not None:
        try:
            await _connection.close()
        except Exception:
            pass
    _connection = None
    _lock = None
    _auto_attempted = False


async def _ensure_cache() -> StoreConnection | None:
    if _connection is not None:
        return _connection
    if _auto_attempted:
        return None
    return await init_search_cache()


def _cache_key(query: str, payload: dict[str, Any]) -> str:
    normalized = " ".join(str(query).strip().lower().split())
    # The payload carries the raw query too; drop it so whitespace/case
    # differences do not produce a different key for the same search.
    other = {key: value for key, value in payload.items() if key != "query"}
    raw = json.dumps(
        {"query": normalized, "payload": other},
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _row_values(row: Any) -> tuple[str, int]:
    if isinstance(row, dict):
        return str(row["result_json"]), int(row["expires_at"])
    return str(row[0]), int(row[1])


def _row_total(row: Any) -> int:
    if row is None:
        return 0
    try:
        return int(row["total"])
    except Exception:
        return int(row[0])


async def _unexpired_count(conn: StoreConnection, table: str = "search_cache") -> int:
    # Table names are internal constants ("search_cache" / "essentials_cache").
    cursor = await conn.execute(
        f"SELECT COUNT(*) AS total FROM {table} WHERE expires_at >= ?",
        (int(time.time()),),
    )
    row = await cursor.fetchone()
    await cursor.close()
    return _row_total(row)


async def search_cache_stats() -> dict[str, Any]:
    """Report the active cache backend and unexpired entry counts."""
    conn = await _ensure_cache()
    if conn is None:
        return {"backend": "disabled", "entries": 0, "essentials_entries": 0}
    try:
        async with _get_lock():
            count = await _unexpired_count(conn, "search_cache")
            essentials_count = await _unexpired_count(conn, "essentials_cache")
            await conn.rollback()
        return {
            "backend": conn.dialect,
            "entries": count,
            "essentials_entries": essentials_count,
        }
    except Exception as exc:
        print(f"[SearchCache] Stats failed: {exc}")
        return {"backend": conn.dialect, "entries": 0, "essentials_entries": 0}


async def get_cached_search(query: str, payload: dict[str, Any]) -> Any | None:
    """Return a cached search payload when present and unexpired."""
    if SEARCH_CACHE_TTL_HOURS <= 0:
        return None
    conn = await _ensure_cache()
    if conn is None:
        return None

    try:
        async with _get_lock():
            cursor = await conn.execute(
                "SELECT result_json, expires_at FROM search_cache WHERE cache_key = ?",
                (_cache_key(query, payload),),
            )
            row = await cursor.fetchone()
            await cursor.close()
            await conn.rollback()
        if row is None:
            return None
        result_json, expires_at = _row_values(row)
        if expires_at < int(time.time()):
            return None
        return json.loads(result_json)
    except Exception as exc:
        print(f"[SearchCache] Read failed: {exc}")
        return None


async def set_cached_search(
    query: str,
    payload: dict[str, Any],
    result: Any,
    *,
    ttl_hours: float | None = None,
) -> None:
    """Store a successful search payload for ``ttl_hours``."""
    ttl = SEARCH_CACHE_TTL_HOURS if ttl_hours is None else ttl_hours
    if ttl <= 0:
        return
    conn = await _ensure_cache()
    if conn is None:
        return

    now = int(time.time())
    expires_at = now + int(ttl * 3600)
    try:
        result_json = json.dumps(result, ensure_ascii=False, default=str)
        async with _get_lock():
            cursor = await conn.execute(
                "INSERT INTO search_cache "
                "(cache_key, query, result_json, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (cache_key) DO UPDATE SET query = excluded.query, "
                "result_json = excluded.result_json, created_at = excluded.created_at, "
                "expires_at = excluded.expires_at",
                (_cache_key(query, payload), query, result_json, now, expires_at),
            )
            await cursor.close()
            cursor = await conn.execute(
                "DELETE FROM search_cache WHERE expires_at < ?", (now,)
            )
            await cursor.close()
            await conn.commit()
    except Exception as exc:
        print(f"[SearchCache] Write failed: {exc}")
        try:
            await conn.rollback()
        except Exception:
            pass


def _essentials_key(destination: str) -> str:
    normalized = " ".join(str(destination).strip().lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


async def get_cached_essentials(destination: str) -> dict[str, Any] | None:
    """Return a cached Essentials block for a destination when unexpired."""
    if ESSENTIALS_CACHE_TTL_HOURS <= 0:
        return None
    conn = await _ensure_cache()
    if conn is None:
        return None
    try:
        async with _get_lock():
            cursor = await conn.execute(
                "SELECT result_json, expires_at FROM essentials_cache WHERE cache_key = ?",
                (_essentials_key(destination),),
            )
            row = await cursor.fetchone()
            await cursor.close()
            await conn.rollback()
        if row is None:
            return None
        result_json, expires_at = _row_values(row)
        if expires_at < int(time.time()):
            return None
        data = json.loads(result_json)
        return data if isinstance(data, dict) else None
    except Exception as exc:
        print(f"[EssentialsCache] Read failed: {exc}")
        return None


async def set_cached_essentials(
    destination: str,
    data: dict[str, Any],
    *,
    ttl_hours: float | None = None,
) -> None:
    """Store a generated Essentials block for a destination."""
    ttl = ESSENTIALS_CACHE_TTL_HOURS if ttl_hours is None else ttl_hours
    if ttl <= 0 or not isinstance(data, dict):
        return
    conn = await _ensure_cache()
    if conn is None:
        return

    now = int(time.time())
    expires_at = now + int(ttl * 3600)
    try:
        result_json = json.dumps(data, ensure_ascii=False, default=str)
        async with _get_lock():
            cursor = await conn.execute(
                "INSERT INTO essentials_cache "
                "(cache_key, destination, result_json, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (cache_key) DO UPDATE SET destination = excluded.destination, "
                "result_json = excluded.result_json, created_at = excluded.created_at, "
                "expires_at = excluded.expires_at",
                (_essentials_key(destination), destination, result_json, now, expires_at),
            )
            await cursor.close()
            cursor = await conn.execute(
                "DELETE FROM essentials_cache WHERE expires_at < ?", (now,)
            )
            await cursor.close()
            await conn.commit()
    except Exception as exc:
        print(f"[EssentialsCache] Write failed: {exc}")
        try:
            await conn.rollback()
        except Exception:
            pass

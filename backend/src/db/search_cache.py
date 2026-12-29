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
"""

_connection: StoreConnection | None = None
_lock: asyncio.Lock | None = None
_init_lock: asyncio.Lock | None = None
_auto_attempted = False
_retry_after = 0.0
AUTO_RETRY_SECONDS = 30.0


def _get_lock() -> asyncio.Lock:
    global _lock
    if _lock is None:
        _lock = asyncio.Lock()
    return _lock


def _get_init_lock() -> asyncio.Lock:
    global _init_lock
    if _init_lock is None:
        _init_lock = asyncio.Lock()
    return _init_lock


async def init_search_cache(
    db_path: str | None = None,
    dsn: str | None = None,
) -> StoreConnection | None:
    """Open the cache store. Explicit paths/dsn are intended for tests."""
    global _connection, _lock, _auto_attempted, _retry_after

    if _connection is not None:
        try:
            await _connection.close()
        except Exception:
            pass
        _connection = None

    target = dsn or (DATABASE_URL if db_path is None else None)
    conn: StoreConnection | None = None
    try:
        if target:
            conn = await asyncio.wait_for(connect_postgres(target), timeout=10)
        else:
            path = Path(db_path or SEARCH_CACHE_DB_PATH)
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = await asyncio.wait_for(connect_sqlite(str(path)), timeout=10)
        await asyncio.wait_for(conn.executescript(_SCHEMA), timeout=10)
        await conn.commit()
    except BaseException as exc:
        print(f"[SearchCache] Disabled: {exc}")
        if conn is not None:
            try:
                await conn.close()
            except Exception:
                pass
        # Leave auto-attempt open so a later search can retry after a transient
        # startup failure or cancellation instead of disabling cache for good.
        if isinstance(exc, asyncio.CancelledError):
            _retry_after = 0.0
            raise
        _retry_after = time.monotonic() + AUTO_RETRY_SECONDS
        return None

    try:
        count = await _unexpired_count(conn)
        await conn.commit()
    except BaseException as exc:
        try:
            await conn.close()
        except Exception:
            pass
        if isinstance(exc, asyncio.CancelledError):
            _retry_after = 0.0
            raise
        _retry_after = time.monotonic() + AUTO_RETRY_SECONDS
        return None
    _connection = conn
    _lock = asyncio.Lock()
    _auto_attempted = True
    _retry_after = 0.0
    print(f"[SearchCache] Ready ({conn.dialect}, {count} unexpired entries)")
    return _connection


async def close_search_cache() -> None:
    """Close the cache store and reset module state (used on shutdown/tests)."""
    global _connection, _lock, _init_lock, _auto_attempted, _retry_after

    if _connection is not None:
        try:
            await _connection.close()
        except Exception:
            pass
    _connection = None
    _lock = None
    _init_lock = None
    _auto_attempted = False
    _retry_after = 0.0


async def _ensure_cache() -> StoreConnection | None:
    if _connection is not None:
        return _connection
    if _auto_attempted or time.monotonic() < _retry_after:
        return None
    async with _get_init_lock():
        if _connection is not None:
            return _connection
        if _auto_attempted or time.monotonic() < _retry_after:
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


def _row_values(row: Any) -> tuple[str, int, int]:
    if isinstance(row, dict):
        return str(row["result_json"]), int(row["expires_at"]), int(row["created_at"])
    return str(row[0]), int(row[1]), int(row[2])


def _row_total(row: Any) -> int:
    if row is None:
        return 0
    try:
        return int(row["total"])
    except Exception:
        return int(row[0])


async def _unexpired_count(conn: StoreConnection) -> int:
    cursor = await conn.execute(
        "SELECT COUNT(*) AS total FROM search_cache WHERE expires_at >= ?",
        (int(time.time()),),
    )
    row = await cursor.fetchone()
    await cursor.close()
    return _row_total(row)


async def search_cache_stats() -> dict[str, Any]:
    """Report the active cache backend and number of unexpired entries."""
    conn = await _ensure_cache()
    if conn is None:
        return {"backend": "disabled", "entries": 0}
    try:
        async with _get_lock():
            try:
                count = await _unexpired_count(conn)
            finally:
                try:
                    await conn.rollback()
                except Exception:
                    pass
        return {"backend": conn.dialect, "entries": count}
    except Exception as exc:
        print(f"[SearchCache] Stats failed: {exc}")
        return {"backend": conn.dialect, "entries": 0}


async def get_cached_search(
    query: str,
    payload: dict[str, Any],
    *,
    ttl_hours: float | None = None,
) -> Any | None:
    """Return a cached search payload when present and unexpired."""
    requested_ttl = SEARCH_CACHE_TTL_HOURS if ttl_hours is None else ttl_hours
    if requested_ttl <= 0:
        return None
    conn = await _ensure_cache()
    if conn is None:
        return None

    try:
        async with _get_lock():
            try:
                cursor = await conn.execute(
                    "SELECT result_json, expires_at, created_at FROM search_cache "
                    "WHERE cache_key = ?",
                    (_cache_key(query, payload),),
                )
                row = await cursor.fetchone()
                await cursor.close()
            finally:
                try:
                    await conn.rollback()
                except Exception:
                    pass
        if row is None:
            return None
        result_json, expires_at, created_at = _row_values(row)
        now = int(time.time())
        if expires_at < now:
            return None
        # Respect the caller's TTL on reads too; a long-lived weather entry may
        # not satisfy a caller that asked for a short-lived lookup.
        if ttl_hours is not None and created_at + int(requested_ttl * 3600) < now:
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
            try:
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
            finally:
                try:
                    await conn.rollback()
                except Exception:
                    pass
    except Exception as exc:
        print(f"[SearchCache] Write failed: {exc}")

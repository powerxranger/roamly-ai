"""SQLite-backed trip history.

Each conversation thread stores its latest structured ``TripPlan`` so the UI
can list and reopen past trips. This module is the persistence seam: a
Postgres implementation can replace it later without changing the graph, the
runner, or the API layer.

Writes are best effort. If the store has not been initialised (tests) or a
write fails, history is simply skipped and the travel response is unaffected.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from src.config.settings import TRIPS_DB_PATH

_connection: aiosqlite.Connection | None = None
# Created during startup so it binds to the application's event loop. Held
# per-store rather than at module import so tests can use their own loop.
_write_lock: asyncio.Lock | None = None

_SCHEMA = """
CREATE TABLE IF NOT EXISTS trips (
    thread_id TEXT PRIMARY KEY,
    user_id TEXT,
    query TEXT,
    title TEXT NOT NULL,
    destination TEXT NOT NULL,
    origin TEXT,
    duration_label TEXT,
    estimated_budget TEXT,
    answer TEXT,
    llm_calls INTEGER NOT NULL DEFAULT 0,
    plan_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trips_updated_at ON trips (updated_at DESC);
"""


async def init_trips_db(db_path: str | None = None) -> None:
    """Open the trip history store and create its schema if needed."""
    global _connection, _write_lock

    if _connection is not None:
        return

    path = Path(db_path or TRIPS_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)

    conn = await aiosqlite.connect(str(path))
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA journal_mode=WAL")
    await conn.execute("PRAGMA busy_timeout=5000")
    await conn.executescript(_SCHEMA)
    await conn.commit()

    _connection = conn
    _write_lock = asyncio.Lock()
    print(f"[Trips] Using trip history store at {path}")


async def close_trips_db() -> None:
    """Close the trip history store (called on application shutdown)."""
    global _connection, _write_lock

    if _connection is not None:
        await _connection.close()

    _connection = None
    _write_lock = None


def _get_connection() -> aiosqlite.Connection | None:
    return _connection


def _get_lock() -> asyncio.Lock:
    global _write_lock

    if _write_lock is None:
        _write_lock = asyncio.Lock()

    return _write_lock


async def upsert_trip(
    *,
    thread_id: str,
    title: str,
    destination: str,
    plan: dict[str, Any],
    query: str | None = None,
    origin: str | None = None,
    duration_label: str | None = None,
    estimated_budget: str | None = None,
    answer: str | None = None,
    llm_calls: int = 0,
    user_id: str | None = None,
    status: str = "completed",
) -> None:
    """Insert a trip or replace the stored plan for an existing thread."""
    conn = _get_connection()
    if conn is None:
        return

    now = datetime.now(timezone.utc).isoformat()

    async with _get_lock():
        await conn.execute(
            """
            INSERT INTO trips (
                thread_id, user_id, query, title, destination, origin,
                duration_label, estimated_budget, answer, llm_calls,
                plan_json, status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(thread_id) DO UPDATE SET
                user_id = excluded.user_id,
                query = excluded.query,
                title = excluded.title,
                destination = excluded.destination,
                origin = excluded.origin,
                duration_label = excluded.duration_label,
                estimated_budget = excluded.estimated_budget,
                answer = excluded.answer,
                llm_calls = excluded.llm_calls,
                plan_json = excluded.plan_json,
                status = excluded.status,
                updated_at = excluded.updated_at
            """,
            (
                thread_id,
                user_id,
                query,
                title,
                destination,
                origin,
                duration_label,
                estimated_budget,
                answer,
                int(llm_calls or 0),
                json.dumps(plan, ensure_ascii=False),
                status,
                now,
                now,
            ),
        )
        await conn.commit()


async def list_trips(limit: int = 50) -> list[dict[str, Any]]:
    """Return recent trips, newest first, without their full plan payload."""
    conn = _get_connection()
    if conn is None:
        return []

    safe_limit = max(1, min(int(limit), 200))

    cursor = await conn.execute(
        """
        SELECT thread_id, title, destination, origin, duration_label,
               estimated_budget, status, created_at, updated_at
        FROM trips
        ORDER BY updated_at DESC
        LIMIT ?
        """,
        (safe_limit,),
    )
    rows = await cursor.fetchall()
    await cursor.close()

    return [dict(row) for row in rows]


async def get_trip(thread_id: str) -> dict[str, Any] | None:
    """Return a trip including its parsed plan, or ``None`` if missing."""
    conn = _get_connection()
    if conn is None:
        return None

    cursor = await conn.execute(
        "SELECT * FROM trips WHERE thread_id = ?",
        (thread_id,),
    )
    row = await cursor.fetchone()
    await cursor.close()

    if row is None:
        return None

    trip = dict(row)
    plan_json = trip.pop("plan_json", None)

    try:
        trip["plan"] = json.loads(plan_json) if plan_json else None
    except (TypeError, json.JSONDecodeError):
        trip["plan"] = None

    return trip


async def delete_trip(thread_id: str) -> bool:
    """Delete a trip. Returns True when a row was removed."""
    conn = _get_connection()
    if conn is None:
        return False

    async with _get_lock():
        cursor = await conn.execute(
            "DELETE FROM trips WHERE thread_id = ?",
            (thread_id,),
        )
        await conn.commit()
        removed = cursor.rowcount > 0
        await cursor.close()

    return removed


async def save_trip_from_result(result: dict[str, Any]) -> None:
    """Persist the finished plan carried in a runner response, if any.

    Conversation-only replies (guardrail, advisor) intentionally do not
    overwrite an existing trip.
    """
    if _get_connection() is None:
        return

    # Advisor/guardrail replies can retain the previous plan in graph state.
    # They must not overwrite the saved trip with a chat answer.
    if result.get("response_type") == "conversation":
        return

    plan = result.get("plan")
    thread_id = result.get("thread_id")

    if not plan or not thread_id:
        return

    destination = plan.get("destination_title") or result.get("destination") or ""

    try:
        await upsert_trip(
            thread_id=thread_id,
            query=result.get("query") or None,
            title=destination or "Untitled trip",
            destination=destination or "Unknown destination",
            origin=plan.get("origin") or None,
            duration_label=plan.get("duration_label") or None,
            estimated_budget=plan.get("estimated_budget") or None,
            answer=result.get("answer") or None,
            llm_calls=int(result.get("llm_calls") or 0),
            plan=plan,
        )
    except Exception as exc:  # history must never fail a travel response
        print(f"[Trips] Failed to persist trip '{thread_id}': {exc}")

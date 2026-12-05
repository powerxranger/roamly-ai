"""SQLite-backed trip history and conversation transcript.

Each conversation thread stores its latest structured ``TripPlan`` plus the
full user/assistant transcript, so reopening a trip restores every turn -
including clarification questions and later chat-only follow-ups - rather
than only the last exchange.

This module is the persistence seam: a Postgres implementation can replace it
later without changing the graph, the runner, or the API layer. Writes are
best effort; history never fails a travel response.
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
    messages_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'completed',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trips_updated_at ON trips (updated_at DESC);
"""


async def init_trips_db(db_path: str | None = None) -> None:
    """Open the trip history store, creating or upgrading its schema."""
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
    await _migrate(conn)
    await conn.commit()

    _connection = conn
    _write_lock = asyncio.Lock()
    print(f"[Trips] Using trip history store at {path}")


async def _migrate(conn: aiosqlite.Connection) -> None:
    """Add columns introduced after the first release, in place."""
    cursor = await conn.execute("PRAGMA table_info(trips)")
    columns = {row[1] for row in await cursor.fetchall()}
    await cursor.close()

    if "messages_json" not in columns:
        await conn.execute(
            "ALTER TABLE trips ADD COLUMN messages_json TEXT NOT NULL DEFAULT '[]'"
        )
        await conn.commit()
        print("[Trips] Migrated store: added conversation transcript column")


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


def _parse_json(value: Any, fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback
    return parsed


def _transcript(row: dict[str, Any], plan: Any) -> list[dict[str, Any]]:
    """Return the stored transcript, or synthesize one for older rows."""
    messages = _parse_json(row.get("messages_json"), [])
    if isinstance(messages, list) and messages:
        return messages

    if row.get("query") or row.get("answer"):
        return [
            {
                "role": "user",
                "content": row.get("query") or "",
                "ts": row.get("created_at") or "",
            },
            {
                "role": "assistant",
                "content": row.get("answer") or "",
                "ts": row.get("updated_at") or "",
                "response_type": "plan" if plan else "conversation",
                "plan": plan,
                "llm_calls": row.get("llm_calls") or 0,
            },
        ]

    return []


async def list_trips(limit: int = 50) -> list[dict[str, Any]]:
    """Return completed trips, newest first, without their plan payloads."""
    conn = _get_connection()
    if conn is None:
        return []

    safe_limit = max(1, min(int(limit), 200))

    cursor = await conn.execute(
        """
        SELECT thread_id, title, destination, origin, duration_label,
               estimated_budget, status, created_at, updated_at, query,
               messages_json
        FROM trips
        ORDER BY updated_at DESC
        LIMIT ?
        """,
        (safe_limit,),
    )
    rows = await cursor.fetchall()
    await cursor.close()

    trips: list[dict[str, Any]] = []

    for row in rows:
        trip = dict(row)
        messages = _parse_json(trip.pop("messages_json", None), [])
        query = trip.pop("query", None)

        # Older drafts may still carry a placeholder title; name them after
        # the first thing the traveler asked so history stays recognisable.
        if trip.get("status") != "completed" and trip.get("title") in (
            None,
            "",
            "Unknown destination",
            "Conversation",
            "Untitled trip",
        ):
            first_user = next(
                (
                    message.get("content")
                    for message in messages
                    if isinstance(message, dict)
                    and message.get("role") == "user"
                    and message.get("content")
                ),
                None,
            )
            trip["title"] = _draft_title(
                first_user or query or "",
                trip.get("destination") or "Conversation",
            )

        trips.append(trip)

    return trips


async def get_trip(thread_id: str) -> dict[str, Any] | None:
    """Return a trip including its parsed plan and full transcript."""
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
    plan = _parse_json(trip.pop("plan_json", None), None)
    messages = _transcript(trip, plan)
    trip.pop("messages_json", None)

    trip["plan"] = plan
    trip["messages"] = messages

    return trip


async def list_thread_ids_without_transcript() -> list[dict[str, Any]]:
    """Rows written before transcripts were persisted (empty transcript)."""
    conn = _get_connection()
    if conn is None:
        return []

    cursor = await conn.execute(
        """
        SELECT thread_id, answer
        FROM trips
        WHERE messages_json IS NULL OR messages_json = '[]'
        """
    )
    rows = await cursor.fetchall()
    await cursor.close()

    return [dict(row) for row in rows]


async def update_trip_transcript(
    thread_id: str, messages: list[dict[str, Any]]
) -> None:
    """Set a trip's transcript without touching its plan or timestamps."""
    conn = _get_connection()
    if conn is None:
        return

    async with _get_lock():
        await conn.execute(
            "UPDATE trips SET messages_json = ? WHERE thread_id = ?",
            (json.dumps(messages, ensure_ascii=False), thread_id),
        )
        await conn.commit()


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


def _new_assistant_turn(result: dict[str, Any], now: str) -> dict[str, Any]:
    plan = result.get("plan") if result.get("response_type") != "conversation" else None

    turn: dict[str, Any] = {
        "role": "assistant",
        "content": result.get("answer") or "",
        "ts": now,
        "response_type": "plan" if plan else "conversation",
        "llm_calls": int(result.get("llm_calls") or 0),
    }

    if plan:
        turn["plan"] = plan

    return turn


def _is_duplicate_turn(
    messages: list[dict[str, Any]],
    query: str,
    answer: str,
) -> bool:
    """Ignore an identical retried turn (same question and same answer)."""
    if len(messages) < 2:
        return False

    last_user, last_assistant = messages[-2], messages[-1]

    return (
        last_user.get("role") == "user"
        and last_user.get("content") == query
        and last_assistant.get("role") == "assistant"
        and last_assistant.get("content") == answer
    )


def _draft_title(query: str, destination: str) -> str:
    """Name a plan-less session after the question that started it."""
    text = (query or "").strip()

    if not text:
        return destination

    return text if len(text) <= 60 else text[:57].rstrip() + "..."


async def save_trip_from_result(result: dict[str, Any]) -> None:
    """Append one conversation turn and, when present, update the trip plan.

    Planning runs update the structured plan and mark the trip completed.
    Clarification and chat-only runs still append their turn so the transcript
    stays complete, but they never replace the saved plan.
    """
    conn = _get_connection()

    if conn is None:
        return

    thread_id = result.get("thread_id")
    query = (result.get("query") or "").strip()
    answer = (result.get("answer") or "").strip()

    if not thread_id or (not query and not answer):
        return

    is_plan = result.get("response_type") != "conversation" and bool(result.get("plan"))
    now = datetime.now(timezone.utc).isoformat()

    try:
        async with _get_lock():
            cursor = await conn.execute(
                "SELECT * FROM trips WHERE thread_id = ?",
                (thread_id,),
            )
            row = await cursor.fetchone()
            await cursor.close()
            existing = dict(row) if row else None

            messages = (
                _parse_json(existing.get("messages_json"), []) if existing else []
            )
            if not isinstance(messages, list):
                messages = []

            if not _is_duplicate_turn(messages, query, answer):
                messages.append({"role": "user", "content": query, "ts": now})
                messages.append(_new_assistant_turn(result, now))

            if is_plan:
                plan = result["plan"]
                destination = (
                    plan.get("destination_title")
                    or result.get("destination")
                    or (existing or {}).get("destination")
                    or "Unknown destination"
                )
                title = destination or "Untitled trip"
                origin = plan.get("origin") or (existing or {}).get("origin")
                duration_label = (
                    plan.get("duration_label") or (existing or {}).get("duration_label")
                )
                estimated_budget = (
                    plan.get("estimated_budget")
                    or (existing or {}).get("estimated_budget")
                )
                plan_json = json.dumps(plan, ensure_ascii=False)
                status = "completed"
                latest_query = query or (existing or {}).get("query")
                latest_answer = answer or (existing or {}).get("answer")
                llm_calls = int(result.get("llm_calls") or 0)
            else:
                destination = (
                    (existing or {}).get("destination")
                    or result.get("destination")
                    or "Conversation"
                )
                title = (existing or {}).get("title") or _draft_title(
                    query, destination
                )
                origin = (existing or {}).get("origin")
                duration_label = (existing or {}).get("duration_label")
                estimated_budget = (existing or {}).get("estimated_budget")
                plan_json = (existing or {}).get("plan_json") or "null"
                status = (existing or {}).get("status") or "draft"
                latest_query = (existing or {}).get("query") or query
                latest_answer = (existing or {}).get("answer") or answer
                llm_calls = int((existing or {}).get("llm_calls") or 0)

            created_at = (existing or {}).get("created_at") or now

            await conn.execute(
                """
                INSERT INTO trips (
                    thread_id, user_id, query, title, destination, origin,
                    duration_label, estimated_budget, answer, llm_calls,
                    plan_json, messages_json, status, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(thread_id) DO UPDATE SET
                    query = excluded.query,
                    title = excluded.title,
                    destination = excluded.destination,
                    origin = excluded.origin,
                    duration_label = excluded.duration_label,
                    estimated_budget = excluded.estimated_budget,
                    answer = excluded.answer,
                    llm_calls = excluded.llm_calls,
                    plan_json = excluded.plan_json,
                    messages_json = excluded.messages_json,
                    status = excluded.status,
                    updated_at = excluded.updated_at
                """,
                (
                    thread_id,
                    (existing or {}).get("user_id"),
                    latest_query,
                    title,
                    destination,
                    origin,
                    duration_label,
                    estimated_budget,
                    latest_answer,
                    llm_calls,
                    plan_json,
                    json.dumps(messages, ensure_ascii=False),
                    status,
                    created_at,
                    now,
                ),
            )
            await conn.commit()
    except Exception as exc:  # history must never fail a travel response
        print(f"[Trips] Failed to persist trip '{thread_id}': {exc}")

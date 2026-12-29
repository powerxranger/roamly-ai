"""Trip history and conversation transcript storage.

Postgres is used in production (``DATABASE_URL``); SQLite keeps local
development and tests zero-config. Both engines share the same schema and
repository through a small connection adapter.

Each conversation thread stores its latest structured ``TripPlan`` plus the
full user/assistant transcript, so reopening a trip restores every turn -
including clarification questions and later chat-only follow-ups - rather
than only the last exchange.

Writes are best effort; history never fails a travel response.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config.settings import DATABASE_URL, TRIPS_DB_PATH
from src.db.connection import (
    StoreConnection,
    connect_postgres,
    connect_sqlite,
)

_connection: StoreConnection | None = None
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
    share_token TEXT,
    shared_at TEXT,
    status TEXT NOT NULL DEFAULT 'completed',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trips_updated_at ON trips (updated_at DESC);

CREATE TABLE IF NOT EXISTS shared_plans (
    token TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    user_id TEXT,
    snapshot_hash TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_shared_plans_thread_hash
ON shared_plans (thread_id, snapshot_hash);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    is_guest INTEGER NOT NULL DEFAULT 1,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_seen_at TEXT
);
"""


async def init_trips_db(
    db_path: str | None = None,
    dsn: str | None = None,
) -> None:
    """Open the trip history store, creating or upgrading its schema.

    ``dsn`` is explicit for tests. With neither argument, ``DATABASE_URL``
    selects Postgres and the local SQLite file is used otherwise.
    """
    global _connection, _write_lock

    if _connection is not None:
        return

    target = dsn or (DATABASE_URL if db_path is None else None)

    if target:
        conn = None
        try:
            conn = await connect_postgres(target)
            await conn.executescript(_SCHEMA)
            await conn.execute(
                "ALTER TABLE trips ADD COLUMN IF NOT EXISTS "
                "messages_json TEXT NOT NULL DEFAULT '[]'"
            )
            await conn.execute(
                "ALTER TABLE trips ADD COLUMN IF NOT EXISTS share_token TEXT"
            )
            await conn.execute(
                "ALTER TABLE trips ADD COLUMN IF NOT EXISTS shared_at TEXT"
            )
            await conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_trips_share_token "
                "ON trips (share_token)"
            )
            await conn.commit()
            _connection = conn
            _write_lock = asyncio.Lock()
            print("[Trips] Using Postgres trip history store")
            return
        except Exception as exc:
            if conn is not None:
                try:
                    await conn.close()
                except Exception:
                    pass
            if dsn:
                raise
            print(
                f"[Trips] Postgres unavailable ({exc}); "
                "falling back to SQLite."
            )

    path = Path(db_path or TRIPS_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)

    conn = await connect_sqlite(str(path))
    await conn.executescript(_SCHEMA)
    await _migrate(conn)
    await conn.commit()

    _connection = conn
    _write_lock = asyncio.Lock()
    print(f"[Trips] Using trip history store at {path}")


async def _migrate(conn: StoreConnection) -> None:
    """Add columns introduced after the first release, in place."""
    cursor = await conn.execute("PRAGMA table_info(trips)")
    columns = {_row_value(row, "name", 1) for row in await cursor.fetchall()}
    await cursor.close()

    if "messages_json" not in columns:
        cursor = await conn.execute(
            "ALTER TABLE trips ADD COLUMN messages_json TEXT NOT NULL DEFAULT '[]'"
        )
        await cursor.close()
        print("[Trips] Migrated store: added conversation transcript column")

    if "share_token" not in columns:
        cursor = await conn.execute(
            "ALTER TABLE trips ADD COLUMN share_token TEXT"
        )
        await cursor.close()
        print("[Trips] Migrated store: added share token column")

    if "shared_at" not in columns:
        cursor = await conn.execute("ALTER TABLE trips ADD COLUMN shared_at TEXT")
        await cursor.close()

    cursor = await conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_trips_share_token "
        "ON trips (share_token)"
    )
    await cursor.close()
    await conn.commit()


async def close_trips_db() -> None:
    """Close the trip history store (called on application shutdown)."""
    global _connection, _write_lock

    try:
        if _connection is not None:
            await _connection.close()
    finally:
        _connection = None
        _write_lock = None


def _get_connection() -> StoreConnection | None:
    return _connection


def get_trips_backend() -> str:
    """Active trip store engine for health and diagnostics."""
    return _connection.dialect if _connection is not None else "uninitialized"


async def ping_trips_db() -> bool:
    """Round-trip a trivial query so health checks exercise the real store."""
    conn = _get_connection()
    if conn is None:
        return False

    try:
        async with _get_lock():
            cursor = None
            try:
                cursor = await conn.execute("SELECT 1")
                await cursor.fetchone()
            finally:
                if cursor is not None:
                    try:
                        await cursor.close()
                    except Exception:
                        pass
                try:
                    await conn.rollback()
                except Exception:
                    pass
        return True
    except Exception as exc:
        print(f"[Trips] Health ping failed: {exc}")
        return False


def _get_lock() -> asyncio.Lock:
    global _write_lock

    if _write_lock is None:
        _write_lock = asyncio.Lock()

    return _write_lock


@asynccontextmanager
async def _read_scope(conn: StoreConnection):
    """Run a read under the store lock and end its transaction afterwards.

    SQLite ignores the rollback for read-only work; Postgres (autocommit=False)
    would otherwise leave the shared connection idle in transaction.
    """
    async with _get_lock():
        try:
            yield
        finally:
            try:
                await conn.rollback()
            except Exception:
                pass


@asynccontextmanager
async def _write_transaction(conn: StoreConnection):
    """Run a write under the store lock, always ending its transaction.

    Committed writes are unaffected by the trailing rollback; early returns and
    exceptions cannot leave a Postgres connection idle in transaction/aborted.
    """
    async with _get_lock():
        try:
            yield
        finally:
            try:
                await conn.rollback()
            except Exception:
                pass


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def create_guest_user() -> dict[str, str]:
    """Create a guest profile and return its one-time bearer token.

    Only the token hash is stored. The first guest created on a store claims
    any trips that were saved before profiles existed, so upgrading does not
    orphan local history.
    """
    conn = _get_connection()

    if conn is None:
        raise RuntimeError("Trip store is not initialized.")

    token = secrets.token_urlsafe(32)
    token_hash = _hash_token(token)
    user_id = f"usr_{secrets.token_hex(12)}"
    now = datetime.now(timezone.utc).isoformat()

    async with _write_transaction(conn):
        cursor = await conn.execute("SELECT COUNT(*) AS total FROM users")
        row = await cursor.fetchone()
        await cursor.close()
        existing_users = int(_row_value(row, "total", 0)) if row else 0

        cursor = await conn.execute(
            """
            INSERT INTO users (id, is_guest, token_hash, created_at, last_seen_at)
            VALUES (?, 1, ?, ?, ?)
            """,
            (user_id, token_hash, now, now),
        )
        await cursor.close()

        if existing_users == 0:
            cursor = await conn.execute(
                "UPDATE trips SET user_id = ? WHERE user_id IS NULL",
                (user_id,),
            )
            claimed = cursor.rowcount
            await cursor.close()
            if claimed:
                print(f"[Trips] Claimed {claimed} legacy trip(s) for the first guest")

        await conn.commit()

    return {"id": user_id, "token": token}


async def get_user_by_token(token: str) -> dict[str, Any] | None:
    """Resolve a guest bearer token, or None when it is unknown."""
    conn = _get_connection()

    if conn is None or not token:
        return None

    cursor = None
    row = None
    async with _read_scope(conn):
        cursor = await conn.execute(
            "SELECT id, is_guest, created_at, last_seen_at FROM users WHERE token_hash = ?",
            (_hash_token(token),),
        )
        row = await cursor.fetchone()
        await cursor.close()

    return dict(row) if row else None


def _parse_json(value: Any, fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback
    return parsed


def _row_value(row: Any, key: str, index: int = 0) -> Any:
    """Read a column by name (Postgres dict rows) or position (SQLite rows)."""
    if isinstance(row, dict):
        return row.get(key)
    return row[index]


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


async def list_trips(user_id: str, limit: int = 50) -> list[dict[str, Any]]:
    """Return this guest's trips, newest first, without plan payloads."""
    conn = _get_connection()
    if conn is None:
        return []

    safe_limit = max(1, min(int(limit), 200))

    cursor = None
    rows = []
    async with _read_scope(conn):
        cursor = await conn.execute(
            """
            SELECT thread_id, title, destination, origin, duration_label,
                   estimated_budget, status, created_at, updated_at, query,
                   messages_json
            FROM trips
            WHERE user_id = ?
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (user_id, safe_limit),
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


async def get_trip(
    thread_id: str, user_id: str | None = None
) -> dict[str, Any] | None:
    """Return a trip including its parsed plan and full transcript.

    Pass ``user_id`` for request-facing reads; omit it for internal jobs.
    """
    conn = _get_connection()
    if conn is None:
        return None

    cursor = None
    row = None
    async with _read_scope(conn):
        if user_id is None:
            cursor = await conn.execute(
                "SELECT * FROM trips WHERE thread_id = ?",
                (thread_id,),
            )
        else:
            cursor = await conn.execute(
                "SELECT * FROM trips WHERE thread_id = ? AND user_id = ?",
                (thread_id, user_id),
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
    # Owner-facing detail payload: keep internal ownership and legacy single-link
    # columns out of the API contract.
    public_fields = (
        "thread_id",
        "query",
        "title",
        "destination",
        "origin",
        "duration_label",
        "estimated_budget",
        "answer",
        "llm_calls",
        "status",
        "created_at",
        "updated_at",
        "plan",
        "messages",
    )
    return {key: trip.get(key) for key in public_fields if key in trip}


def _json_fingerprint(value: Any) -> str:
    canonical = json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _normalise_json_numbers(value: Any) -> Any:
    """Make whole-number floats and ints hash identically across languages.

    Python serialises a whole-number float as ``2400.0`` while JavaScript's
    ``JSON.stringify`` emits ``2400`` after parsing the plan in the browser.
    Normalising both to ``int`` keeps plan-version matching stable.
    """
    if isinstance(value, dict):
        return {key: _normalise_json_numbers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalise_json_numbers(item) for item in value]
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        return int(value)
    return value


def _plan_fingerprint(value: Any) -> str:
    """Fingerprint a plan regardless of browser number normalisation."""
    return _json_fingerprint(_normalise_json_numbers(value))


def _build_plan_snapshot(
    row: dict[str, Any],
    plan: dict[str, Any],
    *,
    query: str | None = None,
    answer: str | None = None,
    llm_calls: Any = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Freeze one plan version into the public share payload shape."""
    now = datetime.now(timezone.utc).isoformat()
    destination = plan.get("destination_title") or row.get("destination") or "Trip"
    return {
        "title": destination,
        "destination": destination,
        "origin": plan.get("origin") or row.get("origin"),
        "duration_label": plan.get("duration_label") or row.get("duration_label"),
        "estimated_budget": plan.get("estimated_budget") or row.get("estimated_budget"),
        "query": query if query is not None else row.get("query"),
        "answer": answer if answer is not None else (row.get("answer") or ""),
        "llm_calls": int(
            llm_calls if llm_calls is not None else (row.get("llm_calls") or 0)
        ),
        "plan": plan,
        "created_at": timestamp or row.get("created_at") or now,
        "updated_at": timestamp or row.get("updated_at") or now,
    }


def _snapshot_for_plan(
    row: dict[str, Any], requested_plan: Any
) -> dict[str, Any] | None:
    """Resolve a plan version from this trip's history into a share snapshot.

    With no requested plan, share the current saved plan. With a plan payload,
    match it against the stored assistant turns so links stay pinned to the
    exact itinerary the traveller clicked Share on.
    """
    current_plan = _parse_json(row.get("plan_json"), None)

    if requested_plan is None:
        if isinstance(current_plan, dict) and current_plan:
            return _build_plan_snapshot(row, current_plan)
        return None

    if not isinstance(requested_plan, dict) or not requested_plan:
        return None

    target_hash = _plan_fingerprint(requested_plan)
    messages = _parse_json(row.get("messages_json"), [])
    if isinstance(messages, list):
        for index in range(len(messages) - 1, -1, -1):
            turn = messages[index]
            if not isinstance(turn, dict) or turn.get("role") != "assistant":
                continue
            turn_plan = turn.get("plan")
            if not isinstance(turn_plan, dict) or _plan_fingerprint(turn_plan) != target_hash:
                continue
            preceding_query = next(
                (
                    earlier.get("content")
                    for earlier in reversed(messages[:index])
                    if isinstance(earlier, dict) and earlier.get("role") == "user"
                ),
                row.get("query"),
            )
            return _build_plan_snapshot(
                row,
                turn_plan,
                query=preceding_query,
                answer=turn.get("content") or "",
                llm_calls=turn.get("llm_calls"),
                timestamp=turn.get("ts") or row.get("updated_at"),
            )

    if isinstance(current_plan, dict) and _plan_fingerprint(current_plan) == target_hash:
        return _build_plan_snapshot(row, current_plan)
    return None


async def create_share_link(
    thread_id: str, user_id: str, plan: Any = None
) -> str | None:
    """Create or return a public read-only snapshot link for a trip plan version."""
    conn = _get_connection()
    if conn is None or not user_id:
        return None

    async with _write_transaction(conn):
        cursor = await conn.execute(
            "SELECT * FROM trips WHERE thread_id = ? AND user_id = ?",
            (thread_id, user_id),
        )
        row = await cursor.fetchone()
        await cursor.close()

        if row is None:
            return None

        trip = dict(row)
        snapshot = _snapshot_for_plan(trip, plan)
        if snapshot is None:
            return None

        snapshot_json = json.dumps(snapshot, ensure_ascii=False)
        snapshot_hash = _json_fingerprint(snapshot)

        cursor = await conn.execute(
            "SELECT token FROM shared_plans "
            "WHERE thread_id = ? AND snapshot_hash = ?",
            (thread_id, snapshot_hash),
        )
        existing_row = await cursor.fetchone()
        await cursor.close()
        if existing_row is not None:
            return str(_row_value(existing_row, "token", 0))

        token = secrets.token_urlsafe(24)
        now = datetime.now(timezone.utc).isoformat()
        cursor = await conn.execute(
            "INSERT INTO shared_plans "
            "(token, thread_id, user_id, snapshot_hash, snapshot_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (token, thread_id, user_id, snapshot_hash, snapshot_json, now),
        )
        await cursor.close()
        await conn.commit()
        return token


async def list_share_links(
    thread_id: str, user_id: str
) -> list[dict[str, Any]] | None:
    """List active share links for one of this guest's trips, newest first."""
    conn = _get_connection()
    if conn is None or not user_id:
        return None

    async with _read_scope(conn):
        cursor = await conn.execute(
            "SELECT thread_id, destination, duration_label, share_token, "
            "shared_at, updated_at FROM trips "
            "WHERE thread_id = ? AND user_id = ?",
            (thread_id, user_id),
        )
        trip_row = await cursor.fetchone()
        await cursor.close()
        if trip_row is None:
            return None

        cursor = await conn.execute(
            "SELECT token, snapshot_json, created_at FROM shared_plans "
            "WHERE thread_id = ? AND user_id = ? "
            "ORDER BY created_at DESC",
            (thread_id, user_id),
        )
        snapshot_rows = await cursor.fetchall()
        await cursor.close()

    trip = dict(trip_row)
    links: list[dict[str, Any]] = []

    for row in snapshot_rows:
        snapshot = _parse_json(_row_value(row, "snapshot_json", 1), {})
        if not isinstance(snapshot, dict):
            snapshot = {}
        links.append(
            {
                "token": str(_row_value(row, "token", 0)),
                "destination": snapshot.get("destination")
                or trip.get("destination")
                or "Trip",
                "duration_label": snapshot.get("duration_label")
                or trip.get("duration_label"),
                "created_at": snapshot.get("created_at")
                or _row_value(row, "created_at", 2)
                or trip.get("updated_at"),
            }
        )

    legacy_token = trip.get("share_token")
    if legacy_token:
        links.append(
            {
                "token": str(legacy_token),
                "destination": trip.get("destination") or "Trip",
                "duration_label": trip.get("duration_label"),
                "created_at": trip.get("shared_at") or trip.get("updated_at"),
            }
        )

    links.sort(key=lambda link: link.get("created_at") or "", reverse=True)
    return links


async def revoke_share_token(
    thread_id: str, user_id: str, token: str
) -> bool:
    """Disable one shared link for a trip without touching its other links."""
    conn = _get_connection()
    if conn is None or not user_id or not token:
        return False

    async with _write_transaction(conn):
        cursor = await conn.execute(
            "DELETE FROM shared_plans "
            "WHERE token = ? AND thread_id = ? AND user_id = ?",
            (token, thread_id, user_id),
        )
        removed_snapshot = cursor.rowcount > 0
        await cursor.close()

        cursor = await conn.execute(
            "UPDATE trips SET share_token = NULL, shared_at = NULL "
            "WHERE thread_id = ? AND user_id = ? AND share_token = ?",
            (thread_id, user_id, token),
        )
        removed_legacy = cursor.rowcount > 0
        await cursor.close()
        await conn.commit()
        return removed_snapshot or removed_legacy


async def revoke_share_link(thread_id: str, user_id: str) -> bool:
    """Disable all public share links for a trip without deleting it."""
    conn = _get_connection()
    if conn is None or not user_id:
        return False

    async with _write_transaction(conn):
        cursor = await conn.execute(
            "SELECT share_token FROM trips WHERE thread_id = ? AND user_id = ?",
            (thread_id, user_id),
        )
        row = await cursor.fetchone()
        await cursor.close()
        if row is None:
            return False

        cursor = await conn.execute(
            "DELETE FROM shared_plans WHERE thread_id = ? AND user_id = ?",
            (thread_id, user_id),
        )
        removed_snapshots = cursor.rowcount > 0
        await cursor.close()

        cursor = await conn.execute(
            "UPDATE trips SET share_token = NULL, shared_at = NULL "
            "WHERE thread_id = ? AND user_id = ? AND share_token IS NOT NULL",
            (thread_id, user_id),
        )
        removed_legacy = cursor.rowcount > 0
        await cursor.close()
        await conn.commit()
        return removed_snapshots or removed_legacy


async def get_shared_trip(token: str) -> dict[str, Any] | None:
    """Resolve a public share token without exposing the owner or transcript."""
    conn = _get_connection()
    if conn is None or not token:
        return None

    async with _read_scope(conn):
        cursor = await conn.execute(
            "SELECT snapshot_json FROM shared_plans WHERE token = ?",
            (token,),
        )
        snapshot_row = await cursor.fetchone()
        await cursor.close()

        if snapshot_row is not None:
            snapshot = _parse_json(_row_value(snapshot_row, "snapshot_json", 0), None)
            if isinstance(snapshot, dict) and isinstance(snapshot.get("plan"), dict):
                # Older snapshots persisted thread_id; never expose internal ids.
                return {key: value for key, value in snapshot.items() if key != "thread_id"}
            return None

        # Legacy links created before plan snapshots read the trip's current plan.
        cursor = await conn.execute(
            """
            SELECT thread_id, title, destination, origin, duration_label,
                   estimated_budget, query, answer, llm_calls, plan_json,
                   created_at, updated_at
            FROM trips
            WHERE share_token = ?
            """,
            (token,),
        )
        row = await cursor.fetchone()
        await cursor.close()

    if row is None:
        return None

    trip = dict(row)
    trip.pop("thread_id", None)
    plan = _parse_json(trip.pop("plan_json", None), None)
    if not plan:
        return None

    trip["plan"] = plan
    return trip


async def list_thread_ids_without_transcript() -> list[dict[str, Any]]:
    """Rows written before transcripts were persisted (empty transcript)."""
    conn = _get_connection()
    if conn is None:
        return []

    cursor = None
    rows = []
    async with _read_scope(conn):
        cursor = await conn.execute(
            """
            SELECT thread_id, answer, created_at, updated_at, llm_calls
            FROM trips
            WHERE messages_json IS NULL OR messages_json = '[]'
            LIMIT 200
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

    async with _write_transaction(conn):
        cursor = await conn.execute(
            "UPDATE trips SET messages_json = ? WHERE thread_id = ?",
            (json.dumps(messages, ensure_ascii=False), thread_id),
        )
        await cursor.close()
        await conn.commit()


async def delete_trip(thread_id: str, user_id: str | None = None) -> bool:
    """Delete a trip. Returns True when a row was removed."""
    conn = _get_connection()
    if conn is None:
        return False

    if user_id is None:
        query = "DELETE FROM trips WHERE thread_id = ?"
        params: tuple[Any, ...] = (thread_id,)
    else:
        query = "DELETE FROM trips WHERE thread_id = ? AND user_id = ?"
        params = (thread_id, user_id)

    async with _write_transaction(conn):
        cursor = await conn.execute(query, params)
        removed = cursor.rowcount > 0
        await cursor.close()
        if removed:
            cursor = await conn.execute(
                "DELETE FROM shared_plans WHERE thread_id = ?",
                (thread_id,),
            )
            await cursor.close()
        await conn.commit()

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

    suggestions = result.get("followup_suggestions")
    if isinstance(suggestions, list) and suggestions:
        turn["followup_suggestions"] = suggestions

    source = result.get("source") or result.get("answer_source")
    if source:
        turn["source"] = source

    image_query = result.get("image_query")
    image_kind = result.get("image_kind") or "none"
    if image_query and image_kind != "none":
        turn["image_query"] = image_query
        turn["image_kind"] = image_kind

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


async def save_trip_from_result(result: dict[str, Any], user_id: str) -> None:
    """Append one conversation turn and, when present, update the trip plan.

    Planning runs update the structured plan and mark the trip completed.
    Clarification and chat-only runs still append their turn so the transcript
    stays complete, but they never replace the saved plan.
    """
    conn = _get_connection()

    if conn is None or not user_id:
        return

    thread_id = result.get("thread_id")
    query = (result.get("query") or "").strip()
    answer = (result.get("answer") or "").strip()

    if not thread_id or (not query and not answer):
        return

    is_plan = result.get("response_type") != "conversation" and bool(result.get("plan"))
    now = datetime.now(timezone.utc).isoformat()

    try:
        async with _write_transaction(conn):
            cursor = await conn.execute(
                "SELECT * FROM trips WHERE thread_id = ?",
                (thread_id,),
            )
            row = await cursor.fetchone()
            await cursor.close()
            existing = dict(row) if row else None

            if existing and existing.get("user_id") != user_id:
                print(
                    f"[Trips] Refusing to overwrite trip '{thread_id}' "
                    "owned by another profile"
                )
                return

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

            cursor = await conn.execute(
                """
                INSERT INTO trips (
                    thread_id, user_id, query, title, destination, origin,
                    duration_label, estimated_budget, answer, llm_calls,
                    plan_json, messages_json, status, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    messages_json = excluded.messages_json,
                    status = excluded.status,
                    updated_at = excluded.updated_at
                """,
                (
                    thread_id,
                    user_id,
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
            await cursor.close()
            await conn.commit()
    except Exception as exc:  # history must never fail a travel response
        print(f"[Trips] Failed to persist trip '{thread_id}': {exc}")

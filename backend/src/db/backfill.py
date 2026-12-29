"""Recover transcripts for trips saved before transcripts were persisted."""

from src.db.transcript import build_transcript
from src.db.trips import list_thread_ids_without_transcript, update_trip_transcript
from src.graph.workflow import get_travel_graph


async def backfill_trip_transcripts() -> None:
    """Rebuild empty transcripts from each thread's LangGraph checkpoint."""
    pending = await list_thread_ids_without_transcript()

    if not pending:
        return

    graph = get_travel_graph()

    for row in pending:
        thread_id = row.get("thread_id")
        if not thread_id:
            continue

        try:
            snapshot = await graph.aget_state(
                {"configurable": {"thread_id": thread_id}}
            )
            values = snapshot.values if snapshot else {}
            messages = values.get("messages") or []

            if not messages:
                continue

            turns = build_transcript(
                messages,
                values.get("plan"),
                row.get("answer"),
                timestamp=row.get("updated_at") or row.get("created_at"),
                llm_calls=row.get("llm_calls") or 0,
            )

            if turns:
                await update_trip_transcript(thread_id, turns)
                print(
                    f"[Trips] Backfilled transcript for {thread_id} "
                    f"({len(turns)} turns)"
                )
        except Exception as exc:  # backfill is best effort
            print(f"[Trips] Could not backfill transcript for {thread_id}: {exc}")

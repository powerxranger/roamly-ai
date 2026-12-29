import asyncio
import hmac
import json
import re
import traceback
from contextlib import asynccontextmanager

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from src.clients.checkpointer import (
    close_checkpointer,
    get_checkpointer,
    get_checkpointer_backend,
    init_checkpointer,
    ping_checkpointer,
)
from src.clients.destination_images import fetch_destination_image_details
from src.db.search_cache import search_cache_stats
from src.db.trips import (
    close_trips_db,
    create_guest_user,
    create_share_link,
    delete_trip,
    get_shared_trip,
    get_trip,
    get_trips_backend,
    get_user_by_token,
    init_trips_db,
    list_share_links,
    list_trips,
    ping_trips_db,
    revoke_share_link,
    revoke_share_token,
)
from src.config.settings import (
    CORS_ORIGINS,
    DATABASE_URL,
    DEEPSEEK_API_KEY,
    DEEPSEEK_MODEL,
    EVAL_API_KEY,
    EVAL_MAX_MESSAGE_CHARS,
    EVAL_MAX_TURNS,
    EVAL_RATE_LIMIT_REQUESTS,
    EVAL_RATE_LIMIT_WINDOW,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    HOST,
    MAX_TRAVEL_MESSAGE_CHARS,
    PORT,
    RATE_LIMIT_ENABLED,
    RATE_LIMIT_IMAGE_REQUESTS,
    RATE_LIMIT_IMAGE_WINDOW,
    RATE_LIMIT_GUEST_CREATE,
    RATE_LIMIT_GUEST_CREATE_WINDOW,
    RATE_LIMIT_MESSAGE_GUEST_BURST,
    RATE_LIMIT_MESSAGE_GUEST_BURST_WINDOW,
    RATE_LIMIT_MESSAGE_GUEST_DAILY,
    RATE_LIMIT_MESSAGE_GUEST_DAILY_WINDOW,
    RATE_LIMIT_MESSAGE_IP_BURST,
    RATE_LIMIT_MESSAGE_IP_BURST_WINDOW,
    RATE_LIMIT_MESSAGE_IP_DAILY,
    RATE_LIMIT_MESSAGE_IP_DAILY_WINDOW,
    RELOAD,
    has_llm_key,
)
from src.eval_api import EvalRequest, extract_messages, run_eval, stream_eval_events
from src.graph.runner import run_travel_agent, stream_travel_agent
from src.utils.rate_limit import (
    RateLimit,
    RateLimitExceeded,
    SlidingWindowLimiter,
    client_ip,
    limit_message,
)
from src.utils.redaction import redact_secrets


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Open durable state on startup and close it cleanly on shutdown."""
    try:
        await asyncio.wait_for(init_checkpointer(), timeout=20)
    except Exception as exc:  # a broken store must not stop the API booting
        print(
            f"[Checkpointer] Durable store unavailable ({exc}); "
            "falling back to in-memory threads."
        )

    try:
        await asyncio.wait_for(init_trips_db(), timeout=15)
    except Exception as exc:  # history is optional; planning must still work
        print(f"[Trips] History store unavailable ({exc}); saving is disabled.")

    # Rebuild the cached graph so it binds to whichever saver is active.
    from src.graph.workflow import get_travel_graph

    get_travel_graph.cache_clear()

    # Initialize clients, graph, and MCP handles before serving traffic so the
    # first user request does not pay the cold-process setup cost.
    try:
        from src.warmup import warm_runtime

        await warm_runtime()
    except Exception as exc:
        print(f"[Warmup] Runtime warm-up skipped ({exc}).")

    # Recover transcripts for trips saved before they were persisted (bounded
    # so a slow legacy store cannot delay startup).
    try:
        from src.db.backfill import backfill_trip_transcripts

        await asyncio.wait_for(backfill_trip_transcripts(), timeout=10)
    except Exception as exc:
        print(f"[Trips] Transcript backfill skipped: {exc}")

    yield

    # Close child processes/MCP sessions and the cache first, then durable
    # stores; every step is isolated so one failure cannot skip the rest.
    try:
        from src.warmup import close_runtime

        await close_runtime()
    except Exception as exc:
        print(f"[Warmup] Runtime shutdown skipped: {exc}")
    try:
        await close_checkpointer()
    except Exception as exc:
        print(f"[Checkpointer] Shutdown close failed: {exc}")
    try:
        await close_trips_db()
    except Exception as exc:
        print(f"[Trips] Shutdown close failed: {exc}")


app = FastAPI(
    title="Roamly AI",
    description="Multi-Agent AI Travel Planner powered by LangGraph",
    version="1.0.0",
    lifespan=lifespan,
)

cors_origins = CORS_ORIGINS
allow_wildcard = "*" in cors_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if allow_wildcard else cors_origins,
    allow_credentials=not allow_wildcard,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)

# Shared in-process counters for the public demo. Restarts reset the budget,
# which is acceptable for a single-instance portfolio deployment.
message_limiter = SlidingWindowLimiter()
eval_limiter = SlidingWindowLimiter()
image_limiter = SlidingWindowLimiter()


@app.exception_handler(RateLimitExceeded)
async def rate_limit_exception_handler(
    request: Request, exc: RateLimitExceeded
) -> JSONResponse:
    """Return the error shape the frontend already knows how to display."""
    return JSONResponse(
        status_code=429,
        content={
            "success": False,
            "error": exc.message,
            "retry_after": exc.retry_after,
        },
        headers={"Retry-After": str(exc.retry_after)},
    )


class TravelRequest(BaseModel):
    message: str = Field(..., max_length=MAX_TRAVEL_MESSAGE_CHARS)
    thread_id: str | None = None
    stream: bool = False


class ShareRequest(BaseModel):
    plan: dict | None = None


_RATE_LIMIT_TEXT_RE = re.compile(r"(?:rate[\s_-]*limit|too many requests)", re.I)
_RATE_LIMIT_STATUS_RE = re.compile(r"\b(?:429|413)\b")


def _missing_llm_keys() -> list[str]:
    """Return the missing-key hint only when no LLM provider is configured."""
    return [] if has_llm_key() else ["DEEPSEEK_API_KEY or GEMINI_API_KEY"]


def _empty_message_response() -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={"success": False, "error": "Message cannot be empty."},
    )


def _exception_status_code(exc: BaseException) -> int | None:
    for attr in ("status_code", "status"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    response = getattr(exc, "response", None)
    value = getattr(response, "status_code", None)
    return value if isinstance(value, int) else None


def _is_provider_rate_limit(exc: BaseException) -> bool:
    status = _exception_status_code(exc)
    if status in (429, 413):
        return True
    if "ratelimit" in type(exc).__name__.lower():
        return True
    text = str(exc)
    return bool(_RATE_LIMIT_TEXT_RE.search(text) or _RATE_LIMIT_STATUS_RE.search(text))


def _travel_error_details(exc: BaseException) -> tuple[int, dict]:
    """Map planner exceptions to one HTTP/SSE error shape for both endpoints."""
    if isinstance(exc, RateLimitExceeded):
        return 429, {"error": exc.message, "retry_after": exc.retry_after}
    if isinstance(exc, PermissionError):
        return 403, {"error": str(exc)}
    if isinstance(exc, ValueError) and not has_llm_key():
        return 428, {"error": str(exc), "missing": _missing_llm_keys()}

    err_msg = redact_secrets(str(exc))
    print("ERROR:", err_msg)
    if _is_provider_rate_limit(exc):
        return 429, {
            "error": (
                "AI rate limit temporarily reached. "
                "Please wait 10-15 seconds and try again."
            ),
            "raw_error": err_msg,
        }
    traceback.print_exc()
    # Never expose internal exception details or provider URLs to clients.
    return 500, {
        "error": "Something went wrong while preparing your plan. Please try again."
    }


async def require_eval_key(
    x_eval_key: str | None = Header(default=None, alias="X-Eval-Key"),
) -> None:
    """Require the static key configured for Verdict eval requests."""
    if not EVAL_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Eval endpoint is not configured. Set EVAL_API_KEY on the backend.",
        )
    if not x_eval_key or not hmac.compare_digest(
        x_eval_key.encode("utf-8"), EVAL_API_KEY.encode("utf-8")
    ):
        raise HTTPException(status_code=401, detail="Invalid or missing X-Eval-Key.")


async def require_user(authorization: str | None = Header(default=None)) -> dict:
    """Resolve the browser-scoped guest token on protected endpoints."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="A guest token is required.")

    token = authorization.split(" ", 1)[1].strip()
    user = await get_user_by_token(token)

    if user is None:
        raise HTTPException(status_code=401, detail="Invalid guest token.")

    return user


async def message_guard(
    request: Request,
    user: dict = Depends(require_user),
) -> dict:
    """Apply a generous message gate before the graph starts.

    The expensive planning path has its own quota after the router classifies
    the request, so greetings and local Q&A do not consume planning budget.
    """
    if not RATE_LIMIT_ENABLED:
        return user

    # Empty messages are rejected with 400 by the handler; they must not spend
    # the caller's message quota.
    if request.method == "POST" and request.url.path.startswith("/api/travel"):
        try:
            payload = await request.json()
            if isinstance(payload, dict):
                message = str(payload.get("message") or "")
                if not message.strip() or len(message) > MAX_TRAVEL_MESSAGE_CHARS:
                    return user
        except Exception:
            pass

    ip = client_ip(request)
    windows = (
        (
            f"message-guest-burst:{user['id']}",
            RateLimit(
                RATE_LIMIT_MESSAGE_GUEST_BURST,
                RATE_LIMIT_MESSAGE_GUEST_BURST_WINDOW,
            ),
        ),
        (
            f"message-guest-daily:{user['id']}",
            RateLimit(
                RATE_LIMIT_MESSAGE_GUEST_DAILY,
                RATE_LIMIT_MESSAGE_GUEST_DAILY_WINDOW,
            ),
        ),
        (
            f"message-ip-burst:{ip}",
            RateLimit(
                RATE_LIMIT_MESSAGE_IP_BURST,
                RATE_LIMIT_MESSAGE_IP_BURST_WINDOW,
            ),
        ),
        (
            f"message-ip-daily:{ip}",
            RateLimit(
                RATE_LIMIT_MESSAGE_IP_DAILY,
                RATE_LIMIT_MESSAGE_IP_DAILY_WINDOW,
            ),
        ),
    )

    blocking_key, retry_after = await message_limiter.hit_all(list(windows))
    if blocking_key is not None:
        raise RateLimitExceeded(
            limit_message(retry_after, "message"), retry_after
        )

    return user


async def _ping_ok(ping) -> bool:
    """Treat a slow or failing ping as unhealthy instead of blocking /health."""
    try:
        return await asyncio.wait_for(ping(), timeout=5)
    except Exception:
        return False


async def _search_cache_health() -> dict[str, object]:
    """Report the search-cache backend and persisted entry count (best effort)."""
    try:
        return await asyncio.wait_for(search_cache_stats(), timeout=5)
    except Exception:
        return {"backend": "unknown", "entries": 0}


async def _storage_health() -> tuple[dict[str, str], dict[str, bool], bool]:
    """Return the active storage backends, their live ping, and usability."""
    storage = {
        "trips": get_trips_backend(),
        "checkpoints": get_checkpointer_backend(),
    }
    database = {
        "trips": await _ping_ok(ping_trips_db),
        "checkpoints": await _ping_ok(ping_checkpointer),
    }
    storage_fallback = bool(DATABASE_URL) and (
        storage["trips"] != "postgres" or storage["checkpoints"] != "postgres"
    )
    healthy = (
        storage["trips"] != "uninitialized"
        and storage["checkpoints"] != "memory"
        and all(database.values())
        and not storage_fallback
    )
    return storage, database, healthy


@app.get("/")
async def root():
    return {
        "name": "Roamly AI API",
        "status": "online",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/health",
    }


# =========================
# Configuration / Health
# =========================

@app.get("/api/config")
async def read_config():
    """Report credential status based on .env configuration."""
    is_ready = has_llm_key()
    configured_providers = []
    if DEEPSEEK_API_KEY:
        configured_providers.append("DeepSeek")
    if GEMINI_API_KEY:
        configured_providers.append("Gemini")

    storage, database, healthy = await _storage_health()

    return JSONResponse(
        content={
            "ready": is_ready,
            "healthy": healthy,
            "configured_providers": configured_providers,
            "storage": storage,
            "database": database,
            "missing": _missing_llm_keys(),
            "credentials": {
                "DEEPSEEK_API_KEY": {
                    "label": "DeepSeek API key (Primary)",
                    "hint": (
                        f"Primary model: {DEEPSEEK_MODEL}. Handles every call "
                        "first when configured. Prepaid, no free tier."
                    ),
                    "placeholder": "sk-...",
                    "configured": bool(DEEPSEEK_API_KEY),
                    "source": "env" if DEEPSEEK_API_KEY else None,
                },
                "GEMINI_API_KEY": {
                    "label": "Google Gemini API key (Fallback)",
                    "hint": (
                        f"Fallback model: {GEMINI_MODEL}. Used when DeepSeek is "
                        "rate limited or unavailable. The free tier is capped "
                        "at 20 requests/day; enabling billing raises it to "
                        "roughly 10,000 requests/day."
                    ),
                    "placeholder": "AIzaSy...",
                    "configured": bool(GEMINI_API_KEY),
                    "source": "env" if GEMINI_API_KEY else None,
                },
            },
        }
    )


@app.api_route("/health", methods=["GET", "HEAD"])
async def health_check():
    is_ready = has_llm_key()
    storage, database, healthy = await _storage_health()
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={
            "status": "ok" if healthy else "degraded",
            "message": (
                "AI Travel Planner API is running"
                if healthy
                else "Storage is unavailable or fell back from configured Postgres."
            ),
            "ready": is_ready,
            "storage": storage,
            "database": database,
            "cache": await _search_cache_health(),
            "missing": _missing_llm_keys(),
        },
    )


# =========================
# Guest profiles
# =========================

@app.post("/api/guest")
async def create_guest(request: Request):
    """Create a browser-scoped guest profile and return its bearer token."""
    if RATE_LIMIT_ENABLED:
        allowed, retry_after, _remaining = await message_limiter.hit(
            f"guest-create:{client_ip(request)}",
            RateLimit(RATE_LIMIT_GUEST_CREATE, RATE_LIMIT_GUEST_CREATE_WINDOW),
        )
        if not allowed:
            raise RateLimitExceeded(
                limit_message(retry_after, "profile"), retry_after
            )

    try:
        guest = await create_guest_user()
    except RuntimeError as exc:
        return JSONResponse(
            status_code=503,
            content={"success": False, "error": str(exc)},
        )

    return {
        "success": True,
        "user_id": guest["id"],
        "token": guest["token"],
    }


# =========================
# Planning
# =========================

async def _stream_sse(events, interval: float = 15.0):
    """Bridge an async event stream to SSE chunks with keep-alive comments."""
    queue: asyncio.Queue = asyncio.Queue()

    async def pump() -> None:
        try:
            async for event in events:
                await queue.put(("event", event))
            await queue.put(("done", None))
        except Exception as exc:  # propagated to the SSE error formatter
            await queue.put(("error", exc))

    task = asyncio.create_task(pump())
    try:
        while True:
            try:
                kind, payload = await asyncio.wait_for(
                    queue.get(), timeout=interval
                )
            except asyncio.TimeoutError:
                yield ": keep-alive\n\n"
                continue
            if kind == "done":
                break
            if kind == "error":
                raise payload
            yield f"data: {json.dumps(payload)}\n\n"
    finally:
        if not task.done():
            task.cancel()
        try:
            await task
        except BaseException:
            pass


@app.post("/api/travel/stream")
async def travel_planner_stream(
    request_data: TravelRequest,
    user=Depends(message_guard),
):
    """Server-Sent Events (SSE) streaming endpoint for real-time multi-agent execution."""
    user_message = request_data.message.strip()

    if not user_message:
        return _empty_message_response()

    async def raw_events():
        async for event_payload in stream_travel_agent(
            user_input=user_message,
            thread_id=request_data.thread_id,
            user_id=user["id"],
        ):
            yield event_payload

    async def sse_event_generator():
        try:
            async for chunk in _stream_sse(raw_events()):
                yield chunk
        except Exception as e:
            status_code, details = _travel_error_details(e)
            err_dict = {
                "event": "error",
                "status_code": status_code,
                **details,
            }
            yield f"data: {json.dumps(err_dict)}\n\n"

    return StreamingResponse(
        sse_event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )


@app.post("/api/travel")
async def travel_planner(
    request_data: TravelRequest,
    user=Depends(message_guard),
):
    if request_data.stream:
        return await travel_planner_stream(request_data, user)

    user_message = request_data.message.strip()
    if not user_message:
        return _empty_message_response()

    try:
        result = await run_travel_agent(
            user_input=user_message,
            thread_id=request_data.thread_id,
            user_id=user["id"],
        )
        return JSONResponse(content=result)
    except Exception as e:
        status_code, details = _travel_error_details(e)
        headers = (
            {"Retry-After": str(details["retry_after"])}
            if "retry_after" in details
            else None
        )
        return JSONResponse(
            status_code=status_code,
            content={"success": False, **details},
            headers=headers,
        )


# =========================
# Verdict evaluation protocol
# =========================

EVAL_USER_ID = "eval_agent"


def _make_eval_stream(tracker: dict[str, str]):
    """Build the per-request stream function and remember its thread id."""

    async def _stream_eval_agent(
        user_input: str,
        thread_id: str | None = None,
        user_id: str | None = None,
    ):
        if thread_id:
            tracker["thread_id"] = str(thread_id)
        async for event in stream_travel_agent(
            user_input=user_input,
            thread_id=thread_id,
            user_id=user_id or EVAL_USER_ID,
            persist=False,
            enforce_quota=False,
        ):
            if event.get("thread_id"):
                tracker["thread_id"] = str(event["thread_id"])
            if event.get("event") == "complete":
                result = event.get("result") or {}
                if result.get("thread_id"):
                    tracker["thread_id"] = str(result["thread_id"])
            yield event

    return _stream_eval_agent


async def _cleanup_eval_thread(thread_id: str | None) -> None:
    """Delete an eval thread once, after the whole eval request finishes."""
    if not thread_id:
        return
    try:
        saver = get_checkpointer()
        delete_thread = getattr(saver, "adelete_thread", None)
        if delete_thread is not None:
            await delete_thread(thread_id)
    except Exception:
        pass


@app.post("/api/eval", dependencies=[Depends(require_eval_key)])
async def eval_agent(payload: EvalRequest, request: Request):
    """Evaluate one generic Verdict task through the existing planning pipeline.

    Returns one JSON payload by default, or SSE events when the client sends
    ``Accept: text/event-stream``. The SSE event names (``node_start``,
    ``node_complete``, ``complete``) match Verdict's generic streaming agent.
    """
    if RATE_LIMIT_ENABLED and EVAL_RATE_LIMIT_REQUESTS > 0:
        allowed, retry_after, _remaining = await eval_limiter.hit(
            f"eval:{client_ip(request)}",
            RateLimit(EVAL_RATE_LIMIT_REQUESTS, EVAL_RATE_LIMIT_WINDOW),
        )
        if not allowed:
            raise RateLimitExceeded(
                limit_message(retry_after, "message"), retry_after
            )

    try:
        messages = extract_messages(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if len(messages) > EVAL_MAX_TURNS:
        raise HTTPException(
            status_code=400,
            detail=f"Eval request supports at most {EVAL_MAX_TURNS} turns.",
        )
    if any(len(message) > EVAL_MAX_MESSAGE_CHARS for message in messages):
        raise HTTPException(
            status_code=400,
            detail=(
                "Eval message exceeds the maximum length of "
                f"{EVAL_MAX_MESSAGE_CHARS} characters."
            ),
        )

    tracker: dict[str, str] = {}
    stream_fn = _make_eval_stream(tracker)
    wants_stream = "text/event-stream" in request.headers.get("accept", "").lower()

    if wants_stream:
        async def raw_eval_events():
            async for event in stream_eval_events(
                payload,
                user_id=EVAL_USER_ID,
                stream_fn=stream_fn,
            ):
                yield event

        async def event_generator():
            try:
                async for chunk in _stream_sse(raw_eval_events()):
                    yield chunk
            except Exception as exc:
                status_code, details = _travel_error_details(exc)
                error_event = {
                    "event": "error",
                    "status_code": status_code,
                    **details,
                }
                yield f"data: {json.dumps(error_event)}\n\n"
            finally:
                await _cleanup_eval_thread(tracker.get("thread_id"))

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    result = None
    try:
        result = await run_eval(
            payload,
            user_id=EVAL_USER_ID,
            stream_fn=stream_fn,
        )
    except Exception as exc:
        status_code, details = _travel_error_details(exc)
        return JSONResponse(
            status_code=status_code,
            content={"success": False, **details},
        )
    finally:
        await _cleanup_eval_thread(
            tracker.get("thread_id")
            or str((result or {}).get("metadata", {}).get("thread_id") or "")
        )
    return result


# =========================
# Destination Imagery
# =========================

@app.get("/api/destination-image")
async def destination_image(name: str, request: Request):
    """Resolve a place or topic photo for postcards, plan heroes, and answers."""
    if RATE_LIMIT_ENABLED and RATE_LIMIT_IMAGE_REQUESTS > 0:
        allowed, retry_after, _remaining = await image_limiter.hit(
            f"image:{client_ip(request)}",
            RateLimit(RATE_LIMIT_IMAGE_REQUESTS, RATE_LIMIT_IMAGE_WINDOW),
        )
        if not allowed:
            raise RateLimitExceeded(
                limit_message(retry_after, "message"), retry_after
            )
    image = await fetch_destination_image_details(name)
    return {
        "success": True,
        "image": image["url"] if image else None,
        "alt": image["alt"] if image else None,
        "credit": image["credit"] if image else None,
        "credit_url": image["credit_url"] if image else None,
    }


# =========================
# Trip History
# =========================

@app.get("/api/trips")
async def read_trips(user=Depends(require_user), limit: int = 50):
    """List this guest's saved trips, newest first."""
    return {"success": True, "trips": await list_trips(user["id"], limit)}


@app.get("/api/trips/{thread_id}")
async def read_trip(thread_id: str, user=Depends(require_user)):
    """Return one saved trip, including its full structured plan."""
    trip = await get_trip(thread_id, user["id"])
    if trip is None:
        return JSONResponse(
            status_code=404,
            content={"success": False, "error": "Trip not found."},
        )
    return {"success": True, "trip": trip}


@app.delete("/api/trips/{thread_id}")
async def remove_trip(thread_id: str, user=Depends(require_user)):
    """Delete one of this guest's saved trips."""
    if not await delete_trip(thread_id, user["id"]):
        return JSONResponse(
            status_code=404,
            content={"success": False, "error": "Trip not found."},
        )
    try:
        saver = get_checkpointer()
        delete_thread = getattr(saver, "adelete_thread", None)
        if delete_thread is not None:
            await delete_thread(thread_id)
    except Exception:
        pass
    return {"success": True}


@app.post("/api/trips/{thread_id}/share")
async def share_trip(
    thread_id: str,
    payload: ShareRequest | None = None,
    user=Depends(require_user),
):
    """Create or return a public snapshot token for one trip plan version."""
    plan = payload.plan if payload else None
    token = await create_share_link(thread_id, user["id"], plan)
    if token is None:
        return JSONResponse(
            status_code=404,
            content={
                "success": False,
                "error": "Trip not found or not ready to share.",
            },
        )
    return {"success": True, "share_token": token}


@app.get("/api/trips/{thread_id}/share")
async def get_trip_share_links(thread_id: str, user=Depends(require_user)):
    """List active public links for one of this guest's trips."""
    links = await list_share_links(thread_id, user["id"])
    if links is None:
        return JSONResponse(
            status_code=404,
            content={"success": False, "error": "Trip not found."},
        )
    return {"success": True, "links": links}


@app.delete("/api/trips/{thread_id}/share/{token}")
async def revoke_trip_share_token(
    thread_id: str, token: str, user=Depends(require_user)
):
    """Disable one shared link for this trip."""
    if not await revoke_share_token(thread_id, user["id"], token):
        return JSONResponse(
            status_code=404,
            content={"success": False, "error": "Shared link not found."},
        )
    return {"success": True}


@app.delete("/api/trips/{thread_id}/share")
async def unshare_trip(thread_id: str, user=Depends(require_user)):
    """Disable this trip's public links without deleting the trip."""
    if not await revoke_share_link(thread_id, user["id"]):
        return JSONResponse(
            status_code=404,
            content={"success": False, "error": "Trip not found."},
        )
    return {"success": True}


@app.get("/api/share/{token}")
async def read_shared_trip(token: str):
    """Public read-only view of a shared itinerary."""
    trip = await get_shared_trip(token)
    if trip is None:
        return JSONResponse(
            status_code=404,
            content={
                "success": False,
                "error": "This shared itinerary is unavailable.",
            },
        )
    return {"success": True, "trip": trip}


@app.head("/", include_in_schema=False)
async def home_head():
    """Hosting platforms probe with HEAD to detect an open port."""
    return Response(status_code=200)


@app.get("/favicon.ico")
async def favicon():
    return JSONResponse(content={})


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=HOST,
        port=PORT,
        reload=RELOAD,
    )

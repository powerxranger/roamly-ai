import asyncio
import json
import os
import traceback
from contextlib import asynccontextmanager

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from src.clients.checkpointer import (
    close_checkpointer,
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
    DEEPSEEK_API_KEY,
    DEEPSEEK_MODEL,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    RATE_LIMIT_ENABLED,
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
    has_llm_key,
)
from src.graph.runner import run_travel_agent, stream_travel_agent
from src.utils.rate_limit import (
    RateLimit,
    RateLimitExceeded,
    SlidingWindowLimiter,
    client_ip,
    limit_message,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Open durable state on startup and close it cleanly on shutdown."""
    try:
        await init_checkpointer()
    except Exception as exc:  # a broken store must not stop the API booting
        print(
            f"[Checkpointer] Durable store unavailable ({exc}); "
            "falling back to in-memory threads."
        )

    try:
        await init_trips_db()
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

    # Recover transcripts for trips saved before they were persisted.
    try:
        from src.db.backfill import backfill_trip_transcripts

        await backfill_trip_transcripts()
    except Exception as exc:
        print(f"[Trips] Transcript backfill skipped: {exc}")

    yield

    await close_trips_db()
    await close_checkpointer()
    try:
        from src.warmup import close_runtime

        await close_runtime()
    except Exception as exc:
        print(f"[Warmup] Runtime shutdown skipped: {exc}")


app = FastAPI(
    title="Roamly AI",
    description="Multi-Agent AI Travel Planner powered by LangGraph",
    version="1.0.0",
    lifespan=lifespan,
)

cors_origins = CORS_ORIGINS or ["*"]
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
    message: str
    thread_id: str | None = None
    stream: bool = False


class ShareRequest(BaseModel):
    plan: dict | None = None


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

    for key, limit in windows:
        allowed, retry_after, _remaining = await message_limiter.hit(key, limit)
        if not allowed:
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
    healthy = (
        storage["trips"] != "uninitialized"
        and storage["checkpoints"] != "memory"
        and all(database.values())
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
            "missing": []
            if is_ready
            else ["DEEPSEEK_API_KEY or GEMINI_API_KEY"],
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
                else "Storage ping failed; trip history or threads are unavailable."
            ),
            "ready": is_ready,
            "storage": storage,
            "database": database,
            "cache": await _search_cache_health(),
            "missing": [] if is_ready else ["DEEPSEEK_API_KEY or GEMINI_API_KEY"],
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

@app.post("/api/travel/stream")
async def travel_planner_stream(
    request_data: TravelRequest,
    user=Depends(message_guard),
):
    """Server-Sent Events (SSE) streaming endpoint for real-time multi-agent execution."""
    user_message = request_data.message.strip()

    if not user_message:
        return JSONResponse(
            status_code=400,
            content={
                "success": False,
                "error": "Message cannot be empty."
            }
        )

    async def sse_event_generator():
        try:
            async for event_payload in stream_travel_agent(
                user_input=user_message,
                thread_id=request_data.thread_id,
                user_id=user["id"],
            ):
                yield f"data: {json.dumps(event_payload)}\n\n"
        except RateLimitExceeded as e:
            err_dict = {
                "event": "error",
                "status_code": 429,
                "error": e.message,
                "retry_after": e.retry_after,
            }
            yield f"data: {json.dumps(err_dict)}\n\n"
        except PermissionError as e:
            err_dict = {
                "event": "error",
                "status_code": 403,
                "error": str(e),
            }
            yield f"data: {json.dumps(err_dict)}\n\n"
        except ValueError as e:
            missing_keys = []
            if not DEEPSEEK_API_KEY and not GEMINI_API_KEY:
                missing_keys = ["DEEPSEEK_API_KEY or GEMINI_API_KEY"]
            err_dict = {
                "event": "error",
                "status_code": 428,
                "error": str(e),
                "missing": missing_keys,
            }
            yield f"data: {json.dumps(err_dict)}\n\n"
        except Exception as e:
            err_msg = str(e)
            status_code = 500
            user_friendly = err_msg
            if "rate_limit_exceeded" in err_msg or "429" in err_msg or "413" in err_msg:
                status_code = 429
                user_friendly = (
                    "AI rate limit temporarily reached. "
                    "Please wait 10-15 seconds and try again."
                )
            print("ERROR in stream:", e)
            traceback.print_exc()
            err_dict = {
                "event": "error",
                "status_code": status_code,
                "error": user_friendly,
                "raw_error": err_msg,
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

    try:
        user_message = request_data.message.strip()

        if not user_message:
            return JSONResponse(
                status_code=400,
                content={
                    "success": False,
                    "error": "Message cannot be empty."
                }
            )

        result = await run_travel_agent(
            user_input=user_message,
            thread_id=request_data.thread_id,
            user_id=user["id"],
        )

        return JSONResponse(
            content={
                "success": True,
                "thread_id": result["thread_id"],
                "response_type": result.get("response_type", "plan"),
                "answer": result["answer"],
                "plan": result.get("plan"),
                "destination": result.get("destination", ""),
                "flight_results": result["flight_results"],
                "hotel_results": result["hotel_results"],
                "weather_results": result.get("weather_results", ""),
                "itinerary": result["itinerary"],
                "followup_suggestions": result.get("followup_suggestions", []),
                "image_query": result.get("image_query"),
                "image_kind": result.get("image_kind", "none"),
                "llm_calls": result["llm_calls"],
                "usage": result.get("usage"),
            }
        )

    except PermissionError as e:
        return JSONResponse(
            status_code=403,
            content={"success": False, "error": str(e)},
        )

    except ValueError as e:
        missing_keys = []
        if not DEEPSEEK_API_KEY and not GEMINI_API_KEY:
            missing_keys = ["DEEPSEEK_API_KEY or GEMINI_API_KEY"]
        return JSONResponse(
            status_code=428,
            content={
                "success": False,
                "error": str(e),
                "missing": missing_keys,
            }
        )

    except RateLimitExceeded as e:
        return JSONResponse(
            status_code=429,
            content={
                "success": False,
                "error": e.message,
                "retry_after": e.retry_after,
            },
            headers={"Retry-After": str(e.retry_after)},
        )

    except Exception as e:
        err_msg = str(e)
        status_code = 500
        user_friendly_error = err_msg

        if "rate_limit_exceeded" in err_msg or "429" in err_msg or "413" in err_msg:
            status_code = 429
            user_friendly_error = (
                "AI rate limit temporarily reached. "
                "Please wait 10-15 seconds and try again."
            )

        print("ERROR:", e)
        traceback.print_exc()

        return JSONResponse(
            status_code=status_code,
            content={
                "success": False,
                "error": user_friendly_error,
                "raw_error": err_msg,
            }
        )


# =========================
# Destination Imagery
# =========================

@app.get("/api/destination-image")
async def destination_image(name: str):
    """Resolve a place or topic photo for postcards, plan heroes, and answers."""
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
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        reload=os.getenv("RELOAD", "true").lower() in ("true", "1", "yes"),
    )

"""
Central configuration for the application runtime.

Environment reads for app configuration live here; standalone child processes
(the weather MCP server) receive their key explicitly through the child env.
"""

import os
from pathlib import Path

import certifi
from dotenv import load_dotenv

SRC_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = SRC_DIR.parent

# Load .env from backend directory or current working directory
load_dotenv(PROJECT_DIR / ".env")
load_dotenv()

# Windows / corporate networks need an explicit CA bundle for outbound TLS.
# Respect a bundle already supplied by the environment/user.
os.environ.setdefault("SSL_CERT_FILE", certifi.where())
os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())


# =========================
# API keys
# =========================

# DeepSeek is the primary provider for every call when its (paid) key is set.
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
# Gemini is the sole emergency fallback.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")

TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY")

# Static key required in the X-Eval-Key header for the Verdict eval endpoint.
EVAL_API_KEY = os.getenv("EVAL_API_KEY", "")
EVAL_MAX_TURNS = int(os.getenv("EVAL_MAX_TURNS", "20"))
EVAL_MAX_MESSAGE_CHARS = int(os.getenv("EVAL_MAX_MESSAGE_CHARS", "4000"))
EVAL_RATE_LIMIT_REQUESTS = int(os.getenv("EVAL_RATE_LIMIT_REQUESTS", "60"))
EVAL_RATE_LIMIT_WINDOW = int(os.getenv("EVAL_RATE_LIMIT_WINDOW", "600"))
# Destination-image endpoint throttle (unauthenticated best-effort lookup).
RATE_LIMIT_IMAGE_REQUESTS = int(os.getenv("RATE_LIMIT_IMAGE_REQUESTS", "120"))
RATE_LIMIT_IMAGE_WINDOW = int(os.getenv("RATE_LIMIT_IMAGE_WINDOW", "600"))
MAX_TRAVEL_MESSAGE_CHARS = int(os.getenv("MAX_TRAVEL_MESSAGE_CHARS", "4000"))


# =========================
# LLM Models & Providers
# =========================

# Primary: DeepSeek Flash via its OpenAI-compatible endpoint. Every agent call
# goes here first when DEEPSEEK_API_KEY is configured.
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-flash")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")

# Sole fallback: Google Gemini Flash (native responseSchema support).
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")

# Per-request timeout (seconds) for every LLM provider. Without this a
# provider that is rate limited, overloaded, or silently hanging blocks the
# fallback chain and the user waits a minute or more for nothing.
LLM_REQUEST_TIMEOUT = float(os.getenv("LLM_REQUEST_TIMEOUT", "15"))
# Itinerary synthesis can emit up to 8,000 output tokens, so it gets a
# separate quality-first timeout.
LLM_REQUEST_TIMEOUT_PLAN = float(os.getenv("LLM_REQUEST_TIMEOUT_PLAN", "90"))

# DeepSeek extended reasoning for itinerary synthesis is opt-in and off by
# default. A/B testing showed thinking off cut itinerary generation ~66% and
# total request time ~46% with comparable plan quality; enable for quality-first
# deployments.
LLM_THINKING_PLAN = os.getenv("LLM_THINKING_PLAN", "false").lower() in {
    "1",
    "true",
    "yes",
    "on",
}

# MCP session/tool deadlines so a stalled search or weather server cannot hang
# a travel request indefinitely.
MCP_INIT_TIMEOUT = float(os.getenv("MCP_INIT_TIMEOUT", "15"))
MCP_TOOL_TIMEOUT = float(os.getenv("MCP_TOOL_TIMEOUT", "25"))

# Per-agent output caps control cost and prevent small tasks from requesting
# unnecessarily large completions. The LLM client maps these limits to each
# provider's supported parameter.
LLM_MAX_TOKENS_ROUTER = int(os.getenv("LLM_MAX_TOKENS_ROUTER", "600"))
LLM_MAX_TOKENS_QUICK_REPLY = int(os.getenv("LLM_MAX_TOKENS_QUICK_REPLY", "800"))
LLM_MAX_TOKENS_RESEARCH = int(os.getenv("LLM_MAX_TOKENS_RESEARCH", "2000"))
LLM_MAX_TOKENS_ESSENTIALS = int(os.getenv("LLM_MAX_TOKENS_ESSENTIALS", "3000"))
LLM_MAX_TOKENS_ADVICE = int(os.getenv("LLM_MAX_TOKENS_ADVICE", "2000"))
LLM_MAX_TOKENS_PLAN = int(os.getenv("LLM_MAX_TOKENS_PLAN", "8000"))


# =========================
# Persistence
# =========================

# Production database. When set, both LangGraph checkpoints and trip history
# use Postgres. When unset, local development and tests use SQLite below.
DATABASE_URL = os.getenv("DATABASE_URL") or None

# Durable LangGraph checkpoint store. SQLite keeps local development
# zero-config; DATABASE_URL switches to the Postgres saver in production.
DATA_DIR = PROJECT_DIR / "data"
CHECKPOINT_DB_PATH = os.getenv(
    "CHECKPOINT_DB_PATH", str(DATA_DIR / "roamly.sqlite")
)

# Trip history store (saved plans for the "My Trips" list). Kept separate from
# the checkpoint file so heavy checkpoint writes never contend with history.
TRIPS_DB_PATH = os.getenv("TRIPS_DB_PATH", str(DATA_DIR / "trips.sqlite"))

# Web-search result cache. Identical queries reuse stored Tavily results so
# repeated plans and evaluation reruns do not spend search credits again.
# TTL is in hours; 0 disables the cache. Uses DATABASE_URL (Postgres) in
# production and a small SQLite file locally so entries survive restarts.
SEARCH_CACHE_TTL_HOURS = float(os.getenv("SEARCH_CACHE_TTL_HOURS", "72"))
SEARCH_CACHE_DB_PATH = os.getenv(
    "SEARCH_CACHE_DB_PATH", str(DATA_DIR / "search_cache.sqlite")
)


# =========================
# Budget policy
# =========================

# Share of the party budget reserved for lodging when hotels are researched
# before the full itinerary budget is assembled (env-overridable).
HOTEL_BUDGET_SHARE = float(os.getenv("HOTEL_BUDGET_SHARE", "0.35"))
# Soft budget categories that may be trimmed deterministically to meet a cap.
BUDGET_SOFT_CATEGORIES = tuple(
    item.strip().lower()
    for item in os.getenv("BUDGET_SOFT_CATEGORIES", "buffer,activities,other").split(",")
    if item.strip()
)


# =========================
# Cross-origin (CORS)
# =========================

def parse_cors_origins(raw: str | None) -> list[str]:
    """Unset defaults to '*'; explicitly empty stays an empty allowlist."""
    if raw is None:
        return ["*"]
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


# Comma-separated origins allowed to call this API from a browser.
# Unset defaults to "*" for demos; an explicitly empty value allows no
# cross-origin browser callers (it no longer silently becomes a wildcard).
CORS_ORIGINS = parse_cors_origins(os.getenv("CORS_ORIGINS"))


# =========================
# Demo rate limits
# =========================

# Public demo protection. Two tiers:
#   1. message gate: every request, cheap support for greetings and Q&A
#   2. planning quota: only the expensive research/synthesis path
# Set RATE_LIMIT_ENABLED=false for local load tests.
RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "true").lower() in {
    "1",
    "true",
    "yes",
    "on",
}

# Message gate per guest. Generous enough that chat turns do not feel limited.
RATE_LIMIT_MESSAGE_GUEST_BURST = int(
    os.getenv("RATE_LIMIT_MESSAGE_GUEST_BURST", "60")
)
RATE_LIMIT_MESSAGE_GUEST_BURST_WINDOW = int(
    os.getenv("RATE_LIMIT_MESSAGE_GUEST_BURST_WINDOW", "600")
)
RATE_LIMIT_MESSAGE_GUEST_DAILY = int(
    os.getenv("RATE_LIMIT_MESSAGE_GUEST_DAILY", "500")
)
RATE_LIMIT_MESSAGE_GUEST_DAILY_WINDOW = int(
    os.getenv("RATE_LIMIT_MESSAGE_GUEST_DAILY_WINDOW", "86400")
)

# Message gate per IP. The backstop against token farming across guests.
RATE_LIMIT_MESSAGE_IP_BURST = int(
    os.getenv("RATE_LIMIT_MESSAGE_IP_BURST", "200")
)
RATE_LIMIT_MESSAGE_IP_BURST_WINDOW = int(
    os.getenv("RATE_LIMIT_MESSAGE_IP_BURST_WINDOW", "600")
)
RATE_LIMIT_MESSAGE_IP_DAILY = int(
    os.getenv("RATE_LIMIT_MESSAGE_IP_DAILY", "1500")
)
RATE_LIMIT_MESSAGE_IP_DAILY_WINDOW = int(
    os.getenv("RATE_LIMIT_MESSAGE_IP_DAILY_WINDOW", "86400")
)

# Planning quota per guest. Counted after the router, so greetings, quick replies,
# and advice do not consume the expensive planning budget.
RATE_LIMIT_PLAN_GUEST_BURST = int(
    os.getenv("RATE_LIMIT_PLAN_GUEST_BURST", "30")
)
RATE_LIMIT_PLAN_GUEST_BURST_WINDOW = int(
    os.getenv("RATE_LIMIT_PLAN_GUEST_BURST_WINDOW", "600")
)
RATE_LIMIT_PLAN_GUEST_DAILY = int(
    os.getenv("RATE_LIMIT_PLAN_GUEST_DAILY", "200")
)
RATE_LIMIT_PLAN_GUEST_DAILY_WINDOW = int(
    os.getenv("RATE_LIMIT_PLAN_GUEST_DAILY_WINDOW", "86400")
)

# Global daily ceiling across every guest. This is the real cost backstop;
# per-guest limits are intentionally generous.
RATE_LIMIT_PLAN_GLOBAL_DAILY = int(
    os.getenv("RATE_LIMIT_PLAN_GLOBAL_DAILY", "1000")
)
RATE_LIMIT_PLAN_GLOBAL_DAILY_WINDOW = int(
    os.getenv("RATE_LIMIT_PLAN_GLOBAL_DAILY_WINDOW", "86400")
)

# New guest profiles per network, to stop one client minting endless tokens.
RATE_LIMIT_GUEST_CREATE = int(os.getenv("RATE_LIMIT_GUEST_CREATE", "300"))
RATE_LIMIT_GUEST_CREATE_WINDOW = int(
    os.getenv("RATE_LIMIT_GUEST_CREATE_WINDOW", "3600")
)


# Proxies whose forwarded client-IP headers may be trusted. Comma-separated IPs
# or CIDRs; defaults cover loopback/private proxy networks used by hosts such as
# Render. Set explicitly (or to an empty value) to tighten for your deployment.
TRUSTED_PROXY_IPS = os.getenv(
    "TRUSTED_PROXY_IPS",
    "127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fc00::/7",
)


# Local uvicorn entrypoint defaults (used only by `python main.py`).
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))
RELOAD = os.getenv("RELOAD", "true").lower() in {"1", "true", "yes"}


def has_llm_key() -> bool:
    """Return True if at least one LLM provider key is configured."""
    return bool(DEEPSEEK_API_KEY or GEMINI_API_KEY)

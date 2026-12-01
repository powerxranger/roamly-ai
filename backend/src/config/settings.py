"""
Central configuration.

Everything that reads the environment lives here, so the rest of the
code never touches os.getenv directly.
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
os.environ["SSL_CERT_FILE"] = certifi.where()
os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()


# =========================
# API keys
# =========================

# DeepSeek is the primary provider for every call when its (paid) key is set.
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
# Gemini is the first fallback; Groq is the last one.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY")


# =========================
# LLM Models & Providers
# =========================

# Primary: DeepSeek Flash via its OpenAI-compatible endpoint. Every agent call
# goes here first when DEEPSEEK_API_KEY is configured.
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-flash")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")

# First fallback: Google Gemini Flash (native responseSchema support).
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
# Cheap Gemini sibling used when the main Gemini model is unavailable.
GEMINI_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")

# Last fallback: Groq (low-latency inference, ~1s, generous free tier)
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_FALLBACK_MODEL = os.getenv("GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b")

# Per-request timeout (seconds) for every LLM provider. Without this a
# provider that is rate limited, overloaded, or silently hanging blocks the
# fallback chain and the user waits a minute or more for nothing.
LLM_REQUEST_TIMEOUT = float(os.getenv("LLM_REQUEST_TIMEOUT", "15"))

# Per-agent output caps. Groq and most OpenAI-compatible gateways reserve the
# requested completion budget against the tokens-per-minute quota before the
# request runs, so a 300-token classifier must not ask for 8,192 tokens: that
# alone can rate-limit the next real call.
LLM_MAX_TOKENS_ROUTER = int(os.getenv("LLM_MAX_TOKENS_ROUTER", "300"))
LLM_MAX_TOKENS_GUARDRAIL = int(os.getenv("LLM_MAX_TOKENS_GUARDRAIL", "800"))
LLM_MAX_TOKENS_RESEARCH = int(os.getenv("LLM_MAX_TOKENS_RESEARCH", "1500"))
LLM_MAX_TOKENS_PLAN = int(os.getenv("LLM_MAX_TOKENS_PLAN", "4000"))


# =========================
# Cross-origin (CORS)
# =========================

# Comma-separated origins allowed to call this API from a browser.
# Defaults to "*" so production deployments (Vercel) and local dev work automatically.
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "*",
    ).split(",")
    if origin.strip()
]


def has_llm_key() -> bool:
    """Return True if at least one LLM provider key is configured."""
    return bool(DEEPSEEK_API_KEY or GEMINI_API_KEY or GROQ_API_KEY)

"""Multi-provider LLM client with automatic fallback: DeepSeek -> Gemini -> Groq.

Every call - planning, routing, guardrail and advisory - uses the same order:

1. DeepSeek (``deepseek-flash``) is the primary for all calls. It is used
   first whenever ``DEEPSEEK_API_KEY`` is set (paid key).
2. Google Gemini is the first fallback: ``gemini-3.6-flash`` followed by the
   cheaper ``gemini-3.5-flash-lite``.
3. Groq is the last fallback: ``openai/gpt-oss-120b`` then ``openai/gpt-oss-20b``.

``prefer`` is kept on the public helpers for compatibility with existing call
sites, but both lanes now share this one priority chain so the paid DeepSeek
key receives every call. A provider whose key is missing (or whose client fails
to initialize) is simply skipped and the next provider takes over.

Every provider has a hard request timeout, so an overloaded or rate-limited
provider fails fast instead of blocking the whole request and the fallbacks.
Per-agent ``max_tokens`` caps stop a 300-token classifier from reserving an
8,192-token slice of a provider's tokens-per-minute quota.
"""

import time
from functools import lru_cache
from itertools import count
from typing import Any, Literal
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from src.config.settings import (
    DEEPSEEK_API_KEY,
    DEEPSEEK_BASE_URL,
    DEEPSEEK_MODEL,
    GEMINI_API_KEY,
    GEMINI_FALLBACK_MODEL,
    GEMINI_MODEL,
    GROQ_API_KEY,
    GROQ_FALLBACK_MODEL,
    GROQ_MODEL,
    LLM_REQUEST_TIMEOUT,
)

ProviderPreference = Literal["capacity", "speed"]

# Sensible ceiling for providers that do not receive a per-agent cap from the
# caller (Gemini, DeepSeek). Providers with a reserve-based TPM quota (Groq)
# always get an explicit cap from the calling agent instead.
_DEFAULT_MAX_TOKENS = 8192


# Shared across provider handlers so every fallback attempt of one logical call
# carries the same attempt number in the log.
_attempt_counter = count(1)
_attempt_started: dict[UUID, tuple[int, float, str]] = {}


class _ProviderLogHandler(BaseCallbackHandler):
    """Print one line per provider attempt: start, success or failure."""

    def __init__(self, label: str) -> None:
        self.label = label

    def on_llm_start(
        self,
        serialized: dict[str, Any],
        prompts: list[str],
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        attempt = next(_attempt_counter)
        _attempt_started[run_id] = (attempt, time.perf_counter(), self.label)
        chars = sum(len(prompt) for prompt in prompts)
        print(
            f"[LLM #{attempt:02d}] -> {self.label} (prompt ~{chars} chars)",
            flush=True,
        )

    def on_llm_end(
        self,
        response: LLMResult,
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        attempt, started, label = _attempt_started.pop(
            run_id, (None, time.perf_counter(), self.label)
        )
        elapsed = time.perf_counter() - started
        usage = (response.llm_output or {}).get("token_usage") or {}
        tokens = ""
        if usage:
            tokens = (
                f" | tokens in={usage.get('prompt_tokens', '?')} "
                f"out={usage.get('completion_tokens', '?')}"
            )
        print(
            f"[LLM #{attempt:02d}] <- {label} OK in {elapsed:.2f}s{tokens}",
            flush=True,
        )

    def on_llm_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        attempt, started, label = _attempt_started.pop(
            run_id, (None, time.perf_counter(), self.label)
        )
        elapsed = time.perf_counter() - started
        detail = str(error).replace("\n", " ")[:180]
        print(
            f"[LLM #{attempt:02d}] !! {label} FAILED after {elapsed:.2f}s: "
            f"{type(error).__name__}: {detail}\n"
            f"[LLM #{attempt:02d}]    -> trying next provider",
            flush=True,
        )


@lru_cache(maxsize=1)
def _build_available_llms() -> list[tuple[str, Any]]:
    """Build the shared clients in priority order (DeepSeek, Gemini, Groq)."""
    clients: list[tuple[str, Any]] = []

    # Priority 1: DeepSeek (paid key, OpenAI-compatible endpoint)
    if DEEPSEEK_API_KEY:
        try:
            from langchain_openai import ChatOpenAI

            clients.append(
                (
                    f"DeepSeek ({DEEPSEEK_MODEL})",
                    ChatOpenAI(
                        model=DEEPSEEK_MODEL,
                        base_url=DEEPSEEK_BASE_URL,
                        api_key=DEEPSEEK_API_KEY,
                        temperature=0.2,
                        max_retries=0,
                        timeout=LLM_REQUEST_TIMEOUT,
                        # Thinking mode is on by default at "high" effort, which
                        # would triple latency on a five-call plan. Off keeps the
                        # responses fast without hurting structured output.
                        extra_body={"thinking": {"type": "disabled"}},
                    ),
                )
            )
        except Exception as e:
            print(f"[LLM] Warning: Failed to initialize DeepSeek client: {e}")

    # Priority 2: Google Gemini (native schema support, first fallback)
    if GEMINI_API_KEY:
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI

            google_clients = [(GEMINI_MODEL, f"Gemini ({GEMINI_MODEL})")]
            if GEMINI_FALLBACK_MODEL and GEMINI_FALLBACK_MODEL != GEMINI_MODEL:
                google_clients.append(
                    (GEMINI_FALLBACK_MODEL, f"Gemini Lite ({GEMINI_FALLBACK_MODEL})")
                )

            for model_name, label in google_clients:
                clients.append(
                    (
                        label,
                        ChatGoogleGenerativeAI(
                            model=model_name,
                            google_api_key=GEMINI_API_KEY,
                            temperature=0.2,
                            max_output_tokens=_DEFAULT_MAX_TOKENS,
                            max_retries=0,
                            timeout=LLM_REQUEST_TIMEOUT,
                        ),
                    )
                )
        except Exception as e:
            print(f"[LLM] Warning: Failed to initialize Gemini client: {e}")

    # Priority 3: Groq (fast, low-latency inference / last fallback)
    if GROQ_API_KEY:
        try:
            from langchain_groq import ChatGroq

            groq_primary = ChatGroq(
                model=GROQ_MODEL,
                api_key=GROQ_API_KEY,
                temperature=0.2,
                max_retries=1,
                max_tokens=_DEFAULT_MAX_TOKENS,
                request_timeout=LLM_REQUEST_TIMEOUT,
            )
            clients.append((f"Groq ({GROQ_MODEL})", groq_primary))

            if GROQ_FALLBACK_MODEL and GROQ_FALLBACK_MODEL != GROQ_MODEL:
                groq_secondary = ChatGroq(
                    model=GROQ_FALLBACK_MODEL,
                    api_key=GROQ_API_KEY,
                    temperature=0.2,
                    max_retries=1,
                    max_tokens=_DEFAULT_MAX_TOKENS,
                    request_timeout=LLM_REQUEST_TIMEOUT,
                )
                clients.append((f"Groq ({GROQ_FALLBACK_MODEL})", groq_secondary))
        except Exception as e:
            print(f"[LLM] Warning: Failed to initialize Groq client: {e}")

    if clients:
        names = [name for name, _ in clients]
        print(f"[LLM] Providers discovered: {' -> '.join(names)}")

    return clients


def _ordered_llms(prefer: ProviderPreference) -> list[tuple[str, Any]]:
    """Return the clients in the global priority order.

    ``prefer`` is accepted for backwards compatibility with existing agents.
    All tasks share the same chain so the paid DeepSeek key always receives the
    first call; Gemini and Groq only run when an earlier provider fails.
    """
    _ = prefer
    return _build_available_llms()


def _with_cap(name: str, runnable: Any, max_tokens: int | None):
    """Apply a per-agent output cap where it actually affects quota.

    Groq reserves the requested completion budget against the tokens-per-minute
    limit before the request runs, so the cap matters there. Gemini bills actual
    output and takes ``max_output_tokens`` instead, while DeepSeek's limits are
    concurrency-based and its endpoint does not accept the renamed parameter, so
    both are left at their configured defaults.
    """
    if not max_tokens or not name.startswith("Groq"):
        return runnable
    return runnable.bind(max_tokens=max_tokens)


@lru_cache(maxsize=16)
def get_llm(prefer: ProviderPreference = "capacity", max_tokens: int | None = None):
    """Return a resilient LLM client with automatic fallbacks across providers."""
    available = _ordered_llms(prefer)
    if not available:
        raise ValueError(
            "No LLM API keys found. Please set DEEPSEEK_API_KEY, GEMINI_API_KEY "
            "or GROQ_API_KEY in your .env file."
        )

    runnables = [
        _with_cap(name, client, max_tokens).with_config(
            callbacks=[_ProviderLogHandler(name)]
        )
        for name, client in available
    ]

    primary = runnables[0]
    if len(runnables) > 1:
        return primary.with_fallbacks(runnables[1:])
    return primary


def _structured_runnable(name: str, client: Any, schema):
    """Build a structured-output runnable using the mode each provider supports."""
    if name.startswith("DeepSeek"):
        # DeepSeek's OpenAI-compatible endpoint exposes JSON mode, not strict
        # json_schema, so the schema is described in the prompt instead.
        # Its API also rejects response_format=json_object unless the word
        # "json" appears in the prompt, and LangChain does not inject the
        # schema into json_mode prompts. Inject the parser's format instructions
        # centrally so every agent gets schema-faithful JSON from DeepSeek.
        from langchain_core.messages import HumanMessage, SystemMessage
        from langchain_core.output_parsers import PydanticOutputParser
        from langchain_core.runnables import RunnableLambda

        try:
            instructions = PydanticOutputParser(pydantic_object=schema).get_format_instructions()
        except Exception:
            instructions = "Respond with a single valid JSON object only."

        def _add_json_hint(messages):
            hint = SystemMessage(content=instructions)
            if isinstance(messages, str):
                return [hint, HumanMessage(content=messages)]
            return [hint, *messages]

        return RunnableLambda(_add_json_hint) | client.with_structured_output(
            schema, method="json_mode"
        )

    try:
        return client.with_structured_output(schema, method="json_schema")
    except Exception:
        return client.with_structured_output(schema)


@lru_cache(maxsize=32)
def get_structured_llm(
    schema,
    prefer: ProviderPreference = "capacity",
    max_tokens: int | None = None,
):
    """Return a structured output LLM runnable with automatic multi-provider fallbacks."""
    available = _ordered_llms(prefer)
    if not available:
        raise ValueError(
            "No LLM API keys found. Please set DEEPSEEK_API_KEY, GEMINI_API_KEY "
            "or GROQ_API_KEY in your .env file."
        )

    structured_runnables = [
        _with_cap(name, _structured_runnable(name, client, schema), max_tokens).with_config(
            callbacks=[_ProviderLogHandler(name)]
        )
        for name, client in available
    ]

    primary = structured_runnables[0]
    if len(structured_runnables) > 1:
        return primary.with_fallbacks(structured_runnables[1:])
    return primary

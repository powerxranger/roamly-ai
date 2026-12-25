"""Multi-provider LLM client with one fallback: DeepSeek -> Gemini.

Every call - planning, routing, quick replies, and advice - uses the same order:

1. DeepSeek (``deepseek-flash``) is the primary for all calls. It is used
   first whenever ``DEEPSEEK_API_KEY`` is set (paid key).
2. Google Gemini (``gemini-3.6-flash``) is the sole emergency fallback.

A provider whose key is missing (or whose client fails to initialize) is
skipped. With only DeepSeek configured, requests use DeepSeek alone; with only
Gemini configured, Gemini handles them directly.

Every provider has a hard request timeout, so an overloaded or rate-limited
provider fails fast instead of blocking the whole request and the fallback.
Per-agent output caps use each provider's supported parameter to control cost
and prevent small tasks from requesting unnecessarily large completions.
"""

import time
from functools import lru_cache
from itertools import count
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from src.config.settings import (
    DEEPSEEK_API_KEY,
    DEEPSEEK_BASE_URL,
    DEEPSEEK_MODEL,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    LLM_REQUEST_TIMEOUT,
    LLM_REQUEST_TIMEOUT_PLAN,
    LLM_THINKING_PLAN,
)

# Gemini default when a caller does not provide a smaller per-agent cap.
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


@lru_cache(maxsize=16)
def _build_available_llms(
    request_timeout: float = LLM_REQUEST_TIMEOUT,
    deepseek_thinking: bool = False,
) -> list[tuple[str, Any]]:
    """Build clients for the requested timeout and DeepSeek thinking mode."""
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
                        timeout=request_timeout,
                        # Thinking is opt-in per call path. Itinerary synthesis
                        # enables it; routing and short responses stay fast.
                        extra_body={
                            "thinking": {
                                "type": "enabled" if deepseek_thinking else "disabled"
                            }
                        },
                    ),
                )
            )
        except Exception as e:
            print(f"[LLM] Warning: Failed to initialize DeepSeek client: {e}")

    # Priority 2: Google Gemini (native schema support, sole fallback)
    if GEMINI_API_KEY:
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI

            clients.append(
                (
                    f"Gemini ({GEMINI_MODEL})",
                    ChatGoogleGenerativeAI(
                        model=GEMINI_MODEL,
                        google_api_key=GEMINI_API_KEY,
                        temperature=0.2,
                        max_output_tokens=_DEFAULT_MAX_TOKENS,
                        max_retries=0,
                        timeout=request_timeout,
                    ),
                )
            )
        except Exception as e:
            print(f"[LLM] Warning: Failed to initialize Gemini client: {e}")

    if clients:
        names = [name for name, _ in clients]
        print(f"[LLM] Providers discovered: {' -> '.join(names)}")

    return clients


def warm_llm_clients() -> None:
    """Build the cached provider clients used by normal and plan-time calls."""
    _build_available_llms(LLM_REQUEST_TIMEOUT, False)
    if (LLM_REQUEST_TIMEOUT_PLAN, LLM_THINKING_PLAN) != (
        LLM_REQUEST_TIMEOUT,
        False,
    ):
        _build_available_llms(LLM_REQUEST_TIMEOUT_PLAN, LLM_THINKING_PLAN)


def _with_cap(name: str, runnable: Any, max_tokens: int | None):
    """Apply a per-agent output cap using the provider's supported parameter."""
    if not max_tokens:
        return runnable
    if name.startswith("Gemini"):
        return runnable.bind(max_output_tokens=max_tokens)
    return runnable.bind(max_tokens=max_tokens)


@lru_cache(maxsize=16)
def get_llm(
    max_tokens: int | None = None,
    timeout: float | None = None,
    thinking: bool = False,
):
    """Return DeepSeek with Gemini as its sole automatic fallback."""
    request_timeout = LLM_REQUEST_TIMEOUT if timeout is None else timeout
    available = _build_available_llms(request_timeout, thinking)
    if not available:
        raise ValueError(
            "No LLM API keys found. Please set DEEPSEEK_API_KEY or "
            "GEMINI_API_KEY in your .env file."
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


def _structured_runnable(
    name: str,
    client: Any,
    schema,
    max_tokens: int | None,
):
    """Build a capped structured-output runnable for the given provider."""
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

        structured = client.with_structured_output(schema, method="json_mode")
        # Bind the cap before adding the prompt-transform step so provider
        # kwargs reach the chat model rather than the RunnableLambda.
        return RunnableLambda(_add_json_hint) | _with_cap(
            name, structured, max_tokens
        )

    try:
        structured = client.with_structured_output(schema, method="json_schema")
    except Exception:
        structured = client.with_structured_output(schema)
    return _with_cap(name, structured, max_tokens)


@lru_cache(maxsize=32)
def get_structured_llm(
    schema,
    max_tokens: int | None = None,
    timeout: float | None = None,
    thinking: bool = False,
):
    """Return structured DeepSeek output with Gemini as the sole fallback."""
    request_timeout = LLM_REQUEST_TIMEOUT if timeout is None else timeout
    available = _build_available_llms(request_timeout, thinking)
    if not available:
        raise ValueError(
            "No LLM API keys found. Please set DEEPSEEK_API_KEY or "
            "GEMINI_API_KEY in your .env file."
        )

    structured_runnables = [
        _structured_runnable(name, client, schema, max_tokens).with_config(
            callbacks=[_ProviderLogHandler(name)]
        )
        for name, client in available
    ]

    primary = structured_runnables[0]
    if len(structured_runnables) > 1:
        return primary.with_fallbacks(structured_runnables[1:])
    return primary

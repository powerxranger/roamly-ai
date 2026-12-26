"""Per-request LLM token accounting.

A ``UsageTracker`` is attached to each graph run's LangChain config. Every
provider attempt reports its token usage to ``on_llm_end``; the tracker sums
totals plus a per-graph-node breakdown so operators can see where a plan's
tokens go. It reads OpenAI-compatible responses (``llm_output.token_usage``)
and providers that expose ``usage_metadata`` on the returned message.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult


def _extract_usage(response: LLMResult) -> tuple[int, int, int | None, str | None]:
    """Return (prompt, completion, cached, model) from a LangChain LLMResult."""
    llm_output = response.llm_output or {}
    usage = llm_output.get("token_usage") or llm_output.get("usage") or {}
    model = llm_output.get("model_name") or llm_output.get("model")

    prompt: int | None = None
    completion: int | None = None
    cached: int | None = None

    if isinstance(usage, dict) and usage:
        if usage.get("prompt_tokens") is not None:
            prompt = int(usage["prompt_tokens"])
        if usage.get("completion_tokens") is not None:
            completion = int(usage["completion_tokens"])
        details = usage.get("prompt_tokens_details")
        if isinstance(details, dict) and details.get("cached_tokens") is not None:
            cached = int(details["cached_tokens"])
        if cached is None:
            for key in ("prompt_cache_hit_tokens", "cache_read_input_tokens"):
                if usage.get(key) is not None:
                    cached = int(usage[key])
                    break

    # Gemini and newer LangChain providers expose usage on the message itself.
    message_prompt = 0
    message_completion = 0
    message_cached = 0
    found_message_usage = False
    for generations in response.generations:
        for generation in generations:
            message = getattr(generation, "message", None)
            metadata = getattr(message, "usage_metadata", None)
            if not isinstance(metadata, dict) or not metadata:
                continue
            found_message_usage = True
            message_prompt += int(metadata.get("input_tokens") or 0)
            message_completion += int(metadata.get("output_tokens") or 0)
            detail = metadata.get("input_token_details")
            if isinstance(detail, dict) and detail.get("cache_read"):
                message_cached += int(detail["cache_read"])

    if prompt is None and completion is None:
        if not found_message_usage:
            return 0, 0, None, model
        prompt, completion = message_prompt, message_completion
        if cached is None and message_cached:
            cached = message_cached
    return int(prompt or 0), int(completion or 0), cached, model


class UsageTracker(BaseCallbackHandler):
    """Accumulate token usage for all LLM calls within one request."""

    def __init__(self) -> None:
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.cached_tokens = 0
        self.calls = 0
        self.models: list[str] = []
        self._nodes: dict[UUID, str] = {}
        self.by_node: dict[str, dict[str, int]] = defaultdict(
            lambda: {"prompt_tokens": 0, "completion_tokens": 0}
        )

    def on_llm_start(
        self,
        serialized: dict[str, Any] | None,
        prompts: list[str],
        *,
        run_id: UUID,
        metadata: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        node = ""
        if isinstance(metadata, dict):
            node = str(metadata.get("langgraph_node") or "")
        self._nodes[run_id] = node or "unknown"

    def on_llm_end(
        self,
        response: LLMResult,
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        prompt, completion, cached, model = _extract_usage(response)
        node = self._nodes.pop(run_id, "unknown")
        self.record(prompt, completion, cached, model, node=node)

    def record(
        self,
        prompt_tokens: int,
        completion_tokens: int,
        cached_tokens: int | None = None,
        model: str | None = None,
        *,
        node: str = "unknown",
    ) -> None:
        if not prompt_tokens and not completion_tokens:
            return
        self.calls += 1
        self.prompt_tokens += int(prompt_tokens)
        self.completion_tokens += int(completion_tokens)
        self.cached_tokens += int(cached_tokens or 0)
        if model:
            name = str(model)
            if name not in self.models:
                self.models.append(name)
        bucket = self.by_node[node]
        bucket["prompt_tokens"] += int(prompt_tokens)
        bucket["completion_tokens"] += int(completion_tokens)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.prompt_tokens + self.completion_tokens,
            "cached_tokens": self.cached_tokens,
            "llm_calls": self.calls,
            "by_node": {
                node: dict(values) for node, values in sorted(self.by_node.items())
            },
        }
        if self.models:
            data["model"] = (
                self.models[0] if len(self.models) == 1 else ", ".join(self.models)
            )
        return data

    def attach(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Attach the usage summary to an API response dict and log one line."""
        usage = self.to_dict()
        payload["usage"] = usage
        log_usage(usage)
        return payload


def log_usage(usage: dict[str, Any]) -> None:
    if not usage or not usage.get("llm_calls"):
        return
    nodes = " ".join(
        f"{node}:{values['prompt_tokens']}+{values['completion_tokens']}"
        for node, values in (usage.get("by_node") or {}).items()
    )
    print(
        f"[Usage] calls={usage['llm_calls']} prompt={usage['prompt_tokens']} "
        f"completion={usage['completion_tokens']} cached={usage['cached_tokens']} "
        f"| {nodes}",
        flush=True,
    )

"""Tests for the DeepSeek -> Gemini LLM fallback chain."""

from unittest.mock import Mock, patch

import pytest
from pydantic import BaseModel

from src.clients.llm import (
    _build_available_llms,
    _deepseek_json_instructions,
    _with_cap,
    get_llm,
    get_structured_llm,
)
from src.config.settings import has_llm_key


class DummySchema(BaseModel):
    summary: str


def _reset_clients() -> None:
    """Drop cached clients so patched keys do not leak between tests."""
    _build_available_llms.cache_clear()
    get_llm.cache_clear()
    get_structured_llm.cache_clear()


@pytest.fixture(autouse=True)
def reset_clients():
    _reset_clients()
    yield
    _reset_clients()


def test_has_llm_key_with_gemini():
    with patch("src.config.settings.GEMINI_API_KEY", "test_gemini_key"), patch(
        "src.config.settings.DEEPSEEK_API_KEY", None
    ):
        assert has_llm_key() is True


def test_has_llm_key_with_deepseek_only():
    with patch("src.config.settings.GEMINI_API_KEY", None), patch(
        "src.config.settings.DEEPSEEK_API_KEY", "test_deepseek_key"
    ):
        assert has_llm_key() is True


def test_has_llm_key_empty():
    with patch("src.config.settings.GEMINI_API_KEY", None), patch(
        "src.config.settings.DEEPSEEK_API_KEY", None
    ):
        assert has_llm_key() is False


def test_build_available_llms_priority_order():
    with patch("src.clients.llm.GEMINI_API_KEY", "test_gemini_key"), patch(
        "src.clients.llm.DEEPSEEK_API_KEY", "test_deepseek_key"
    ):
        clients = _build_available_llms()

        assert len(clients) == 2
        assert clients[0][0].startswith("DeepSeek")
        assert clients[1][0].startswith("Gemini (")


def test_deepseek_is_used_without_fallback_when_gemini_is_not_configured():
    with patch("src.clients.llm.GEMINI_API_KEY", None), patch(
        "src.clients.llm.DEEPSEEK_API_KEY", "test_deepseek_key"
    ):
        clients = _build_available_llms()

        assert len(clients) == 1
        assert clients[0][0].startswith("DeepSeek")


def test_get_structured_llm_has_exactly_one_fallback():
    with patch("src.clients.llm.DEEPSEEK_API_KEY", "test_deepseek_key"), patch(
        "src.clients.llm.GEMINI_API_KEY", "test_gemini_key"
    ):
        runnable = get_structured_llm(DummySchema)

        assert hasattr(runnable, "fallbacks")
        assert len(runnable.fallbacks) == 1


def test_custom_request_timeout_is_forwarded_to_both_providers():
    with patch("src.clients.llm.DEEPSEEK_API_KEY", "test_deepseek_key"), patch(
        "src.clients.llm.GEMINI_API_KEY", "test_gemini_key"
    ), patch("langchain_openai.ChatOpenAI") as deepseek_client, patch(
        "langchain_google_genai.ChatGoogleGenerativeAI"
    ) as gemini_client:
        _build_available_llms(90)

        assert deepseek_client.call_args.kwargs["timeout"] == 90
        assert gemini_client.call_args.kwargs["timeout"] == 90


def test_deepseek_thinking_is_opt_in_per_call_path():
    with patch("src.clients.llm.DEEPSEEK_API_KEY", "test_deepseek_key"), patch(
        "src.clients.llm.GEMINI_API_KEY", None
    ), patch("langchain_openai.ChatOpenAI") as deepseek_client:
        _build_available_llms(15, False)
        _build_available_llms(90, True)

        fast_kwargs = deepseek_client.call_args_list[0].kwargs
        planning_kwargs = deepseek_client.call_args_list[1].kwargs
        assert fast_kwargs["extra_body"] == {"thinking": {"type": "disabled"}}
        assert planning_kwargs["extra_body"] == {"thinking": {"type": "enabled"}}


def test_output_cap_uses_deepseek_parameter():
    runnable = Mock()
    runnable.bind.return_value = runnable

    assert _with_cap("DeepSeek", runnable, 300) is runnable
    runnable.bind.assert_called_once_with(max_tokens=300)


def test_output_cap_uses_gemini_parameter():
    runnable = Mock()
    runnable.bind.return_value = runnable

    assert _with_cap("Gemini", runnable, 1500) is runnable
    runnable.bind.assert_called_once_with(max_output_tokens=1500)


def test_get_llm_has_exactly_one_fallback():
    with patch("src.clients.llm.DEEPSEEK_API_KEY", "test_deepseek_key"), patch(
        "src.clients.llm.GEMINI_API_KEY", "test_gemini_key"
    ):
        runnable = get_llm()

        assert hasattr(runnable, "fallbacks")
        assert len(runnable.fallbacks) == 1


def test_deepseek_json_hint_is_compact_and_includes_json_keyword():
    hint = _deepseek_json_instructions(DummySchema)

    assert hint.startswith("Respond with one valid JSON object only")
    assert "json" in hint.lower()
    assert "summary" in hint
    assert len(hint) < 500

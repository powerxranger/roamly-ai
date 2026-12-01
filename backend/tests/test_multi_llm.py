"""Tests for the DeepSeek -> Gemini -> Groq LLM fallback chain."""

from unittest.mock import patch

from pydantic import BaseModel

from src.clients.llm import _build_available_llms, _ordered_llms, get_structured_llm
from src.config.settings import has_llm_key


class DummySchema(BaseModel):
    summary: str


def _reset_clients() -> None:
    """Drop the cached client list so patched keys take effect."""
    _build_available_llms.cache_clear()
    get_structured_llm.cache_clear()


def test_has_llm_key_with_gemini():
    with patch("src.config.settings.GEMINI_API_KEY", "test_gemini_key"):
        with patch("src.config.settings.GROQ_API_KEY", None):
            with patch("src.config.settings.DEEPSEEK_API_KEY", None):
                assert has_llm_key() is True


def test_has_llm_key_with_groq():
    with patch("src.config.settings.GEMINI_API_KEY", None):
        with patch("src.config.settings.GROQ_API_KEY", "test_groq_key"):
            with patch("src.config.settings.DEEPSEEK_API_KEY", None):
                assert has_llm_key() is True


def test_has_llm_key_with_deepseek_only():
    with patch("src.config.settings.GEMINI_API_KEY", None):
        with patch("src.config.settings.GROQ_API_KEY", None):
            with patch("src.config.settings.DEEPSEEK_API_KEY", "test_deepseek_key"):
                assert has_llm_key() is True


def test_has_llm_key_empty():
    with patch("src.config.settings.GEMINI_API_KEY", None):
        with patch("src.config.settings.GROQ_API_KEY", None):
            with patch("src.config.settings.DEEPSEEK_API_KEY", None):
                assert has_llm_key() is False


def test_build_available_llms_priority_order():
    _reset_clients()
    with patch("src.clients.llm.GEMINI_API_KEY", "test_gemini_key"):
        with patch("src.clients.llm.DEEPSEEK_API_KEY", "test_deepseek_key"):
            with patch("src.clients.llm.GROQ_API_KEY", "test_groq_key"):
                clients = _build_available_llms()
                assert len(clients) >= 4
                # DeepSeek receives every call first; fallbacks follow in order.
                assert clients[0][0].startswith("DeepSeek")
                assert clients[1][0].startswith("Gemini (")
                assert clients[2][0].startswith("Gemini Lite")
                assert clients[3][0].startswith("Groq")


def test_capacity_lane_starts_with_deepseek():
    _reset_clients()
    with patch("src.clients.llm.GEMINI_API_KEY", "test_gemini_key"):
        with patch("src.clients.llm.DEEPSEEK_API_KEY", "test_deepseek_key"):
            with patch("src.clients.llm.GROQ_API_KEY", "test_groq_key"):
                names = [name for name, _ in _ordered_llms("capacity")]
                assert names[0].startswith("DeepSeek")
                assert names[1].startswith("Gemini (")
                assert names[-1].startswith("Groq")


def test_speed_lane_also_puts_deepseek_first():
    _reset_clients()
    with patch("src.clients.llm.GEMINI_API_KEY", "test_gemini_key"):
        with patch("src.clients.llm.DEEPSEEK_API_KEY", "test_deepseek_key"):
            with patch("src.clients.llm.GROQ_API_KEY", "test_groq_key"):
                names = [name for name, _ in _ordered_llms("speed")]
                assert names[0].startswith("DeepSeek")
                assert names[1].startswith("Gemini (")
                assert names[-1].startswith("Groq")


def test_get_structured_llm_fallback_chain():
    _reset_clients()
    with patch("src.clients.llm.DEEPSEEK_API_KEY", "test_deepseek_key"):
        with patch("src.clients.llm.GEMINI_API_KEY", "test_gemini_key"):
            with patch("src.clients.llm.GROQ_API_KEY", "test_groq_key"):
                runnable = get_structured_llm(DummySchema)
                # Should be a RunnableWithFallbacks with DeepSeek as primary.
                assert hasattr(runnable, "fallbacks")
                assert len(runnable.fallbacks) >= 2

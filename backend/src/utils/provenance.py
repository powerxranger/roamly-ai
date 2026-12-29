"""Data provenance labels shared by research agents.

Prompts and UI copy must not imply live/verified research when an agent fell
back to general model knowledge after a search outage or empty result set.
"""

from __future__ import annotations

OPENWEATHER = "openweather"
LIVE_SEARCH = "live_search"
SEASONAL_GUIDANCE = "seasonal_guidance"
GENERAL_GUIDANCE = "general_guidance"
MODEL_KNOWLEDGE = "model_knowledge"

_SOURCE_LABELS = {
    OPENWEATHER: "OpenWeather API",
    LIVE_SEARCH: "Live Web Search (Tavily)",
    SEASONAL_GUIDANCE: "Seasonal climate guidance",
    GENERAL_GUIDANCE: "General seasonal guidance",
    MODEL_KNOWLEDGE: "Model knowledge (no live search)",
}


def source_label(source: str | None) -> str:
    """Human-readable label for a stored provenance value."""
    return _SOURCE_LABELS.get(str(source or "").strip().lower(), "Source unavailable")

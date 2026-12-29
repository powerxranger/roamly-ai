"""Fetches weather and forecast for the destination and emits structured Weather."""

import calendar
import json
import re
from datetime import date
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.agents.prompts import WEATHER_PROMPT
from src.clients.llm import get_structured_llm
from src.config.settings import LLM_MAX_TOKENS_RESEARCH
from src.graph.state import TripState
from src.mcp_servers.weather_tools import forecast_mcp_search
from src.mcp_servers.web_search import tavily_mcp_search
from src.models.trip import Weather
from src.utils.llm_calls import count_llm_calls
from src.utils.provenance import (
    GENERAL_GUIDANCE,
    LIVE_SEARCH,
    OPENWEATHER,
    source_label,
)

_MONTH_NAMES: dict[str, int] = {
    name.lower(): index for index, name in enumerate(calendar.month_name) if name
}
_MONTH_NAMES.update(
    {name.lower(): index for index, name in enumerate(calendar.month_abbr) if name}
)
_MONTH_NAMES["sept"] = 9
_RELATIVE_WINDOW_TERMS = (
    "today",
    "tonight",
    "tomorrow",
    "this weekend",
    "this week",
    "next few days",
)
_SEASON_WORDS = (
    "spring",
    "summer",
    "autumn",
    "fall",
    "winter",
    "monsoon",
    "rainy season",
    "dry season",
)
_CONCRETE_RELATIVE_TERMS = _RELATIVE_WINDOW_TERMS + (
    "next week",
    "next weekend",
    "next month",
)


def _contains_word(text: str, term: str) -> bool:
    """Whole-word/phrase match so 'fall' does not match 'waterfall' or 'rainfall'."""
    return re.search(rf"(?<![a-z]){re.escape(term)}(?![a-z])", text) is not None


def _has_concrete_timeline(timeline: str) -> bool:
    """True when the timeline names a date, month, season, or relative window.

    Bare duration words such as "weekend" (from "3-day weekend") are not dates.
    Treating them as dates makes live search return this week's forecast, so the
    plan ends up describing a season the traveler never mentioned.

    This is the fallback when the router did not supply timeline_precision;
    prefer the structured field when it is available.
    """
    if not timeline:
        return False
    text = timeline.lower()
    if re.search(r"\b(19|20)\d{2}\b", text):
        return True
    if re.search(r"\b\d{4}-\d{2}-\d{2}\b", text):
        return True
    if any(re.search(rf"\b{re.escape(name)}\b", text) for name in _MONTH_NAMES):
        return True
    if any(_contains_word(text, word) for word in _SEASON_WORDS):
        return True
    return any(_contains_word(text, term) for term in _CONCRETE_RELATIVE_TERMS)


def _timeline_is_concrete(timeline: str, precision: str | None) -> bool:
    """Prefer the router's structured timeline_precision; fall back to heuristics.

    Older checkpointed state may not carry the field, so a missing or unknown
    value falls back to the word-boundary timeline heuristic.
    """
    if precision in {"exact", "month", "season"}:
        return bool(timeline.strip())
    if precision == "unspecified":
        return False
    return _has_concrete_timeline(timeline)


def _iso_date(value: Any) -> str | None:
    """Return a normalized YYYY-MM-DD date string, or None when invalid/absent."""
    if not value:
        return None
    try:
        return date.fromisoformat(str(value).strip()).isoformat()
    except ValueError:
        return None


def _forecast_covers_window(
    start: str | None, end: str | None, forecast_dates: list[str]
) -> bool:
    """True when a concrete structured trip window overlaps the forecast window."""
    trip_start = _iso_date(start) or _iso_date(end)
    trip_end = _iso_date(end) or trip_start
    if not trip_start or not trip_end:
        return False
    forecast = [parsed for day in forecast_dates if (parsed := _iso_date(day))]
    if not forecast:
        return False
    return trip_start <= max(forecast) and trip_end >= min(forecast)


def _forecast_covers_timeline(timeline: str, forecast_dates: list[str]) -> bool:
    """Return True only when the trip timeline falls inside the live forecast window.

    OpenWeather's free forecast covers roughly the next five days. Using it for
    a trip months away would present today's weather as the trip forecast, so
    any month, season, or date outside that window must use seasonal climate
    research instead.
    """
    if not timeline or not forecast_dates:
        return False

    text = timeline.lower()
    if any(_contains_word(text, term) for term in _RELATIVE_WINDOW_TERMS):
        return True

    iso_pattern = r"\b\d{4}-\d{2}-\d{2}\b"
    if re.search(iso_pattern, text):
        mentioned_iso = set(re.findall(iso_pattern, text))
        return any(day in mentioned_iso for day in forecast_dates)

    forecast_months: set[int] = set()
    forecast_days: set[int] = set()
    forecast_years: set[int] = set()
    for day in forecast_dates:
        try:
            parsed = date.fromisoformat(day)
        except ValueError:
            continue
        forecast_months.add(parsed.month)
        forecast_days.add(parsed.day)
        forecast_years.add(parsed.year)

    mentioned_months = {
        number
        for name, number in _MONTH_NAMES.items()
        if re.search(rf"\b{re.escape(name)}\b", text)
    }
    if not (mentioned_months & forecast_months):
        return False

    mentioned_years = {int(year) for year in re.findall(r"\b(20\d{2})\b", text)}
    if mentioned_years and not (mentioned_years & forecast_years):
        return False

    mentioned_days = {
        int(day)
        for day in re.findall(r"\b(\d{1,2})\b", text)
        if 1 <= int(day) <= 31
    }
    if mentioned_days:
        return bool(mentioned_days & forecast_days)
    return True


def _has_weather_content(plan: Weather) -> bool:
    """True when the structured weather output has usable traveler-facing content."""
    return bool(
        (plan.forecast_summary or "").strip()
        or (plan.temperature or "").strip()
        or (plan.current_conditions or "").strip()
    )


def _parse_weather_data(raw: Any) -> dict:
    """Extract the forecast dict returned by the OpenWeather MCP tool.

    MCP tool results can arrive as a dict, a tool-message object with
    ``content``, or a list of content blocks. Only JSON text is decoded; no
    Python-literal fallback is attempted on untrusted tool output.
    """
    if isinstance(raw, dict):
        if "daily_forecast" in raw or "forecast" in raw:
            return raw
        content = raw.get("content")
        if content is None:
            return {}
    else:
        content = getattr(raw, "content", raw)
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict):
                if "daily_forecast" in block or "forecast" in block:
                    return block
                text = block.get("text")
                if isinstance(text, str) and text.strip():
                    content = text
                    break
            else:
                text = getattr(block, "text", None)
                if isinstance(text, str) and text.strip():
                    content = text
                    break
        else:
            return {}
    if not isinstance(content, str):
        return {}
    try:
        parsed = json.loads(content)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


async def check_weather(state: TripState):
    intent = state.get("intent") or {}
    intent_type = intent.get("intent_type", "new_trip")
    existing_model = state.get("weather_data")

    # Skip when the router decided climate intel is not needed
    if not intent.get("needs_weather", True):
        return {}

    destination = state.get("destination") or state.get("query", "")
    city = intent.get("primary_city") or destination
    if not city:
        raise RuntimeError("Weather requires a destination or primary city to retrieve weather data.")

    raw_timeline = intent.get("travel_dates") or state.get("travel_dates") or ""
    precision = intent.get("timeline_precision")
    if not isinstance(precision, str):
        precision = None
    window_start = _iso_date(
        intent.get("travel_start_date") or state.get("travel_start_date")
    )
    window_end = _iso_date(
        intent.get("travel_end_date") or state.get("travel_end_date")
    )
    timeline = raw_timeline if _timeline_is_concrete(raw_timeline, precision) else ""
    if not timeline and (window_start or window_end):
        timeline = " to ".join(day for day in (window_start, window_end) if day)
    weather_data = ""
    weather_source = ""
    data_note = ""

    # Step 1: fetch the live short-range forecast, but only when the trip has a
    # concrete timeline and those dates actually fall inside its window.
    forecast_dict: dict = {}
    if timeline:
        try:
            raw_forecast = await forecast_mcp_search(city)
            forecast_dict = _parse_weather_data(raw_forecast)
        except Exception as e:
            print(f"[Weather] OpenWeather MCP forecast error for '{city}': {e}.")

    daily_items = forecast_dict.get("daily_forecast") or forecast_dict.get("forecast") or []
    if not isinstance(daily_items, list):
        daily_items = []
    forecast_dates = [
        str(item.get("date"))
        for item in daily_items
        if isinstance(item, dict) and item.get("date")
    ]

    covers_forecast = (
        _forecast_covers_window(window_start, window_end, forecast_dates)
        if (window_start or window_end)
        else _forecast_covers_timeline(timeline, forecast_dates)
    )
    if daily_items and covers_forecast:
        day_lines = []
        for d in daily_items:
            if isinstance(d, dict):
                day_label = f"{d.get('date', '')} ({d.get('day', '')})".strip()
                temp_high = d.get("temp_max") or d.get("temperature", "")
                temp_low = d.get("temp_min", "")
                cond = d.get("weather") or d.get("condition", "Clear")
                hum = d.get("humidity", "")
                rain_p = d.get("rain_probability", "")

                line_parts = [day_label]
                if temp_high != "":
                    line_parts.append(f"Daytime: {temp_high}°C")
                if temp_low != "":
                    line_parts.append(f"Low: {temp_low}°C")
                line_parts.append(f"Conditions: {cond}")
                if hum != "":
                    line_parts.append(f"Humidity: {hum}%")
                if rain_p != "":
                    line_parts.append(f"Rain Probability: {rain_p}%")
                day_lines.append(" - " + ", ".join(line_parts))

        weather_data = (
            f"LIVE OpenWeather forecast for {city} (travel timeline: {timeline}; "
            f"forecast window: {forecast_dates[0]} to {forecast_dates[-1]}):\n"
            + "\n".join(day_lines)
        )
        weather_source = OPENWEATHER
        data_note = (
            "LIVE FORECAST: a short-range meteorological forecast that overlaps "
            "the travel dates."
        )
        print(
            f"[Weather] [Source: OpenWeather MCP] Retrieved multi-day forecast for "
            f"'{city}' ({len(daily_items)} days)."
        )
    else:
        # Step 2: seasonal climate research for trips outside the forecast window
        # (or with no dates). Never present today's forecast as a future trip's.
        try:
            if timeline:
                search_query = (
                    f"{city} weather {timeline} average temperature rainfall "
                    "what to pack"
                )
                header = (
                    f"SEASONAL CLIMATE GUIDANCE for {city} (travel timeline: "
                    f"{timeline}; typical climate for that time of year, not a "
                    "date-specific forecast)"
                )
                data_note = (
                    "SEASONAL CLIMATE GUIDANCE: typical conditions for the stated "
                    "month/season from live web search, not a daily forecast."
                )
            else:
                search_query = (
                    f"{city} weather by month average temperature rainfall "
                    "what to pack"
                )
                header = (
                    f"SEASONAL CLIMATE GUIDANCE for {city} (no travel dates were "
                    "provided; use general seasonal guidance and do not assume a "
                    "particular season)"
                )
                data_note = (
                    "SEASONAL CLIMATE GUIDANCE with NO TRAVEL DATES: do not assume "
                    "a particular month or season; present general seasonal "
                    "guidance."
                )

            print(
                f"[Weather] [Source: Tavily Live Search] Climate guidance for "
                f"'{city}' ({timeline or 'undated'})..."
            )
            weather_search_results = await tavily_mcp_search(
                search_query, cache_ttl_hours=168
            )
            if not weather_search_results:
                raise RuntimeError(f"no climate search results for '{city}'")
            weather_data = (
                f"{header}\nLive web search results:\n{weather_search_results}"
            )
            weather_source = LIVE_SEARCH
        except Exception as e:
            if existing_model and intent_type != "new_trip":
                weather_plan = Weather(**existing_model)
                model_dict = weather_plan.model_dump()
                return {
                    "weather_data": model_dict,
                    "weather": state.get("weather", ""),
                    "messages": [AIMessage(content="Preserved existing weather data.")],
                    "llm_calls": count_llm_calls(0),
                }
            # Live climate research is unavailable (for example the search plan
            # quota is exhausted). Fall back to clearly-labelled general
            # seasonal guidance from model knowledge; never present it as a
            # dated forecast and never leak the outage into traveler-facing text.
            print(
                f"[Weather] Live climate search unavailable for '{city}' ({e}). "
                "Using general seasonal guidance."
            )
            if timeline:
                header = (
                    f"NO LIVE SOURCE AVAILABLE for {city} (travel timeline: {timeline}). "
                    "The live climate lookup failed, so provide widely known typical "
                    "seasonal conditions for this destination and season from general "
                    "knowledge."
                )
            else:
                header = (
                    f"NO LIVE SOURCE AVAILABLE for {city} (no travel dates were "
                    "provided). Provide general seasonal guidance from general "
                    "knowledge without assuming a specific month."
                )
            weather_data = header
            data_note = (
                "NO LIVE SOURCE AVAILABLE: the live climate lookup failed. Provide "
                "widely known general seasonal expectations for this destination and "
                "season from general knowledge, labelled as general seasonal guidance "
                "rather than a dated forecast. If no dates were given, give general "
                "seasonal guidance without assuming a season. Never mention search "
                "errors or outages in traveler-facing text."
            )
            weather_source = GENERAL_GUIDANCE

    # Single structured LLM call to build the Weather
    try:
        structured_llm = get_structured_llm(
            Weather, max_tokens=LLM_MAX_TOKENS_RESEARCH
        )
        prompt = WEATHER_PROMPT.format(
            destination=city,
            travel_timeline=timeline or "Not specified",
            data_note=data_note,
            weather_data=weather_data,
        )
        # timeline is empty for vague duration words like "weekend", so the
        # plan stores no timeline instead of an invented season.

        messages = [
            SystemMessage(content="You are an expert travel assistant. Analyze the meteorological data and emit structured climate metrics and tailored packing recommendations for the specified timeline."),
            HumanMessage(content=prompt),
        ]
        weather_plan: Weather = await structured_llm.ainvoke(messages)
        if not _has_weather_content(weather_plan):
            # Structured outputs occasionally come back all-null (for example
            # when strict grounding meets unusable source text). Retry once
            # before treating it as a failure.
            weather_plan = await structured_llm.ainvoke(messages)
        if not _has_weather_content(weather_plan):
            raise RuntimeError(
                f"Weather model returned no usable guidance for '{city}'."
            )
        weather_plan.timeline = timeline or None
        weather_plan.source = weather_source

    except Exception as e:
        if existing_model and intent_type != "new_trip":
            weather_plan = Weather(**existing_model)
        else:
            raise RuntimeError(f"Weather failed to structure weather plan for '{city}': {e}") from e

    model_dict = weather_plan.model_dump()
    label = source_label(weather_source)
    timeline_header = f"Travel Timeline: {timeline}\n" if timeline else ""
    formatted_text = (
        f"Data Source: {label}\n"
        f"{timeline_header}"
        f"Conditions: {weather_plan.current_conditions}\n"
        f"Temperature: {weather_plan.temperature}\n"
        f"Forecast Outlook: {weather_plan.forecast_summary}\n\n"
        f"Packing Essentials:\n" +
        "\n".join(f"- {p}" for p in weather_plan.packing_list)
    )

    return {
        "weather_data": model_dict,
        "weather": formatted_text,
        "messages": [
            AIMessage(content=f"Weather intelligence fetched via {label}")
        ],
        "llm_calls": count_llm_calls(),
    }

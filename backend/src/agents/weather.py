"""Fetches weather and forecast for the destination and emits structured Weather."""

import json
from datetime import date, timedelta
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.agents.prompts import WEATHER_PROMPT
from src.clients.llm import get_structured_llm
from src.config.settings import LLM_MAX_TOKENS_RESEARCH
from src.graph.state import TripState
from src.mcp_servers.weather_tools import forecast_mcp_search
from src.mcp_servers.web_search import tavily_mcp_search
from src.models.trip import Weather
from src.utils.agent_messages import WEATHER_PRESERVED_MESSAGE, WEATHER_STATUS_PREFIX
from src.utils.llm_calls import count_llm_calls
from src.utils.provenance import (
    GENERAL_GUIDANCE,
    LIVE_SEARCH,
    OPENWEATHER,
    source_label,
)
from src.utils.redaction import redact_secrets

def _iso_date(value: Any) -> str | None:
    """Return a normalized YYYY-MM-DD date string, or None when invalid/absent."""
    if not value:
        return None
    try:
        return date.fromisoformat(str(value).strip()).isoformat()
    except ValueError:
        return None


def _weather_timeline(
    intent: dict[str, Any], state: dict[str, Any]
) -> tuple[str, str | None, str | None]:
    """Resolve timeline text and ISO window from structured router fields only.

    No word lists are consulted. A missing/legacy timeline_precision is treated
    as unspecified so old checkpoints do not accidentally present generic
    seasonal search as a dated forecast.
    """
    raw_timeline = str(intent.get("travel_dates") or state.get("travel_dates") or "").strip()
    precision = intent.get("timeline_precision")
    window_start = _iso_date(
        intent.get("travel_start_date") or state.get("travel_start_date")
    )
    window_end = _iso_date(
        intent.get("travel_end_date") or state.get("travel_end_date")
    )
    timeline = raw_timeline if precision in {"exact", "month", "season"} and raw_timeline else ""
    if not timeline and (window_start or window_end):
        timeline = " to ".join(day for day in (window_start, window_end) if day)
    return timeline, window_start, window_end


def _forecast_covers_window(
    start: str | None, end: str | None, forecast_dates: list[str]
) -> bool:
    """True only when the forecast covers every day of the structured trip window.

    OpenWeather's forecast is short-range (about 5 days). A trip window that is
    wider than the forecast must use seasonal climate guidance instead of
    presenting a partial forecast as the outlook for the whole trip.
    """
    trip_start = _iso_date(start) or _iso_date(end)
    trip_end = _iso_date(end) or trip_start
    if not trip_start or not trip_end or trip_start > trip_end:
        return False
    forecast = {
        parsed for day in forecast_dates if (parsed := _iso_date(day))
    }
    if not forecast:
        return False
    day = date.fromisoformat(trip_start)
    last = date.fromisoformat(trip_end)
    while day <= last:
        if day.isoformat() not in forecast:
            return False
        day += timedelta(days=1)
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

    timeline, window_start, window_end = _weather_timeline(intent, state)
    weather_data = ""
    weather_source = ""
    data_note = ""

    # Step 1: fetch the live short-range forecast only for a concrete structured
    # date window; everything else uses seasonal climate guidance.
    forecast_dict: dict = {}
    if window_start or window_end:
        try:
            raw_forecast = await forecast_mcp_search(city)
            forecast_dict = _parse_weather_data(raw_forecast)
        except Exception as e:
            print(f"[Weather] OpenWeather MCP forecast error for '{city}': {redact_secrets(e)}.")

    daily_items = forecast_dict.get("daily_forecast") or forecast_dict.get("forecast") or []
    if not isinstance(daily_items, list):
        daily_items = []
    all_forecast_dates = [
        str(item.get("date"))
        for item in daily_items
        if isinstance(item, dict) and item.get("date")
    ]

    if daily_items and _forecast_covers_window(window_start, window_end, all_forecast_dates):
        trip_start = _iso_date(window_start)
        trip_end = _iso_date(window_end) or trip_start
        in_window = [
            item
            for item in daily_items
            if isinstance(item, dict)
            and (
                not (trip_start or trip_end)
                or (
                    _iso_date(item.get("date"))
                    and (not trip_start or _iso_date(item.get("date")) >= trip_start)
                    and (not trip_end or _iso_date(item.get("date")) <= trip_end)
                )
            )
        ]
        daily_items = in_window or daily_items
        forecast_dates = [
            str(item.get("date"))
            for item in daily_items
            if isinstance(item, dict) and item.get("date")
        ]
        day_lines = []
        for d in daily_items:
            if isinstance(d, dict):
                day_label = f"{d.get('date', '')} ({d.get('day', '')})".strip()
                high_value = d.get("temp_max")
                temp_high = high_value if high_value is not None else d.get("temperature", "")
                low_value = d.get("temp_min")
                temp_low = low_value if low_value is not None else ""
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
                    "messages": [AIMessage(content=WEATHER_PRESERVED_MESSAGE)],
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

    # Single structured LLM call to build the Weather (retry counted if used)
    llm_increment = 0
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
        llm_increment = 1
        if not _has_weather_content(weather_plan):
            # Structured outputs occasionally come back all-null (for example
            # when strict grounding meets unusable source text). Retry once
            # before treating it as a failure.
            llm_increment = 2
            weather_plan = await structured_llm.ainvoke(messages)
        if not _has_weather_content(weather_plan):
            raise RuntimeError(
                f"Weather model returned no usable guidance for '{city}'."
            )
        weather_plan.timeline = timeline or None
        weather_plan.source = weather_source

    except Exception as e:
        if existing_model and intent_type not in {
            "new_trip",
            "edit_itinerary",
            "change_hotels",
            "change_transit",
        }:
            weather_plan = Weather(**existing_model)
            weather_source = weather_plan.source or weather_source
            timeline = weather_plan.timeline or timeline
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
            AIMessage(content=f"{WEATHER_STATUS_PREFIX} via {label}")
        ],
        "llm_calls": count_llm_calls(llm_increment),
    }

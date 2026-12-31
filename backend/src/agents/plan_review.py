"""Structured review of a generated itinerary before it is returned.

The reviewer checks the draft against the traveler's requests, the binding trip
constraints, and the authoritative transit/accommodation contexts. It reports
only material defects (missing requested coverage, cross-section contradictions,
infeasible pacing, grounding errors); the itinerary node then does one repair
retry with those corrections. The review is fail-open: if no LLM key is
configured or the review call fails, the draft is returned unchanged.
"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field, field_validator

from src.clients.llm import get_structured_llm
from src.config.settings import LLM_MAX_TOKENS_ROUTER, has_llm_key
from src.models.trip import Itinerary

_MAX_ISSUES = 5


class PlanReview(BaseModel):
    """Material defects a careful reviewer would force the plan to fix."""

    issues: list[str] = Field(
        default_factory=list,
        description=(
            "Concrete material defects that must be fixed in the itinerary; empty when "
            "the plan is ready to deliver."
        ),
    )

    @field_validator("issues", mode="before")
    @classmethod
    def coerce_issues(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item or "").strip()]
        return []


_REVIEW_SYSTEM_PROMPT = (
    "You are a strict travel-plan reviewer. Report only concrete, material "
    "defects that would make a careful human reviewer force the itinerary to "
    "be fixed before delivery."
)

_REVIEW_PROMPT = """Review the draft itinerary below against the traveler's request(s), the binding trip constraints, and the authoritative transit and accommodation contexts.

Traveler request(s), latest last:
{requests}

Binding trip constraints:
{constraints}

Transit context (authoritative):
{flights}

Accommodation context (authoritative hotel bases/nights):
{hotels}

Draft itinerary (JSON):
{draft}

Report only MATERIAL defects from these categories:
1. Missing requested coverage: an explicitly requested destination city, day trip, interest, stay type or experience, transit mode, or stated pace/group need is absent from the actual day plan, stays, or transit.
2. Mode and request fidelity: a self-drive road trip that adds flights or an airport hotel; a requested rail/train trip that uses flights when the Transit Context makes the requested mode possible; a final day that ignores the Transit Context's return leg or invents a flight/airport departure from a different city for a self-drive or rail loop; a requested city or day trip replaced by a "not feasible" note instead of being scheduled.
3. Cross-section contradictions: summary/overview versus days (for example presenting a narrowed route as the full loop, or naming a final city the days do not end in); sights named in the overview or recommendations but never scheduled; overnight bases/nights that disagree with the listed stays; claimed nights or a final night that contradict the trip length or listed stays (an N-day trip has N-1 nights); leftover references to a dropped place.
4. Feasibility and pacing: a day needing more than about 5 hours of driving or 8 hours of transit (tighter for families with kids), a final-day day trip or major sight that leaves the return journey unresolved or unrealistic, a day packed with several major sights spread across distant areas, a one-night island/city stop that forces a long ferry or transfer day, or a route that cannot fit the trip length.
5. Grounding errors: a stay placed in the wrong city or area, clearly contradictory transit durations or times, an out-of-season activity presented as a highlight, or non-stay budget lines that plainly contradict the listed fare/price ranges (the system reconciles the stays line from the listed hotel rates automatically).

Do not report cosmetic nits, optional tips, missing timed-entry notes, minor style issues, or things that are merely nice to have. List at most 5 issues, each as one concrete instruction to the itinerary writer. When a requested city, day trip, interest, or mode is hard to fit, instruct the writer to keep it and adjust the surrounding days, timing, or pacing — never to drop the request or switch to a different transport mode. If there are no material defects, return an empty issues list."""


def _requests_block(history: list[str], query: str) -> str:
    requests = [str(item).strip() for item in (history or []) if str(item or "").strip()]
    current = str(query or "").strip()
    if current and (not requests or requests[-1] != current):
        requests.append(current)
    recent = requests[-4:]
    if not recent:
        return "(not provided)"
    return "\n".join(f"{index}. {text}" for index, text in enumerate(recent, start=1))


def _compact_flights(flight_data: dict[str, Any] | None) -> dict[str, Any]:
    data = flight_data or {}
    keep = (
        "origin",
        "destination",
        "return_city",
        "primary_mode",
        "route_type",
        "mode_summary",
        "duration",
        "fare_range",
    )
    compact: dict[str, Any] = {}
    for key in keep:
        value = data.get(key)
        if value not in (None, "", []):
            compact[key] = value
    summary = str(data.get("summary") or "").strip()
    if summary:
        compact["summary"] = summary[:500]
    for option_key in ("train_option", "road_option"):
        option = data.get(option_key)
        if isinstance(option, dict):
            option_bits = {
                key: option.get(key)
                for key in ("mode", "duration", "fare_range")
                if option.get(key) not in (None, "", [])
            }
            if option_bits:
                compact[option_key] = option_bits
    return compact


def _compact_hotels(hotel_data: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    compact: list[dict[str, Any]] = []
    for hotel in hotel_data or []:
        if not isinstance(hotel, dict):
            continue
        compact.append(
            {
                "name": hotel.get("name"),
                "city": hotel.get("city"),
                "nights": hotel.get("nights"),
                "price_range": hotel.get("price_range"),
                "location": hotel.get("location"),
            }
        )
    return compact


def _compact_draft(draft: Itinerary) -> dict[str, Any]:
    days = []
    for day in draft.days or []:
        days.append(
            {
                "day": day.day_number,
                "title": day.title,
                "morning": day.morning,
                "afternoon": day.afternoon,
                "evening": day.evening,
                "highlights": list(day.highlights or []),
            }
        )
    return {
        "destination": draft.destination,
        "destination_title": draft.destination_title,
        "duration_days": len(days),
        "summary": draft.summary,
        "stay_choice": draft.stay_choice,
        "budget_items": [
            item.model_dump() if hasattr(item, "model_dump") else item
            for item in (draft.budget_items or [])
        ],
        "estimated_budget": draft.estimated_budget,
        "days": days,
        "recommendations": list(draft.recommendations or []),
    }


def build_review_prompt(
    *,
    query: str,
    history: list[str] | None,
    constraints: str,
    flight_data: dict[str, Any] | None,
    hotel_data: list[dict[str, Any]] | None,
    draft: Itinerary,
) -> str:
    """Render the reviewer input from the request, contexts, and draft plan."""
    return _REVIEW_PROMPT.format(
        requests=_requests_block(list(history or []), query),
        constraints=str(constraints or "").strip() or "(none)",
        flights=json.dumps(_compact_flights(flight_data), ensure_ascii=False, indent=1),
        hotels=json.dumps(_compact_hotels(hotel_data), ensure_ascii=False, indent=1)[:4000],
        draft=json.dumps(_compact_draft(draft), ensure_ascii=False, indent=1)[:16000],
    )


async def review_plan(
    *,
    query: str,
    history: list[str] | None,
    constraints: str,
    flight_data: dict[str, Any] | None,
    hotel_data: list[dict[str, Any]] | None,
    draft: Itinerary,
    expected_days: int | None = None,
) -> list[str]:
    """Return material defects in the draft plan, or [] when clean/unavailable."""
    if not has_llm_key():
        return []
    prompt = build_review_prompt(
        query=query,
        history=history,
        constraints=constraints,
        flight_data=flight_data,
        hotel_data=hotel_data,
        draft=draft,
    )
    if expected_days:
        prompt += f"\n\nRequired day count: {expected_days}."
    try:
        reviewer = get_structured_llm(PlanReview, max_tokens=LLM_MAX_TOKENS_ROUTER)
        review = await reviewer.ainvoke(
            [
                SystemMessage(content=_REVIEW_SYSTEM_PROMPT),
                HumanMessage(content=prompt),
            ]
        )
    except Exception as exc:  # fail open: never block a plan on the reviewer
        print(f"[PlanReview] Review skipped ({type(exc).__name__}); keeping draft.")
        return []
    raw_issues = getattr(review, "issues", None)
    if raw_issues is None and isinstance(review, dict):
        raw_issues = review.get("issues")
    issues: list[str] = []
    seen: set[str] = set()
    for item in raw_issues or []:
        text = " ".join(str(item or "").split())[:280]
        if not text or text.lower() in seen:
            continue
        seen.add(text.lower())
        issues.append(text)
        if len(issues) >= _MAX_ISSUES:
            break
    return issues

"""Researches destination essentials in parallel with the other research steps."""

import re
from datetime import datetime, timezone

from langchain_core.messages import HumanMessage, SystemMessage

from src.agents.prompts import ESSENTIALS_PROMPT
from src.clients.llm import get_structured_llm
from src.config.settings import LLM_MAX_TOKENS_ESSENTIALS
from src.db.search_cache import get_cached_essentials, set_cached_essentials
from src.graph.state import TripState
from src.mcp_servers.web_search import tavily_mcp_search
from src.models.trip import Essentials
from src.utils.llm_calls import count_llm_calls


_EMERGENCY_KEYWORDS = ("police", "ambulance", "embassy", "emergency", "fire")
_EMERGENCY_NUMBER_PATTERN = re.compile(r"\b(?:1\d{2,3}|911)\b")


def _has_emergency_signal(text: str) -> bool:
    """True when the combined research text looks like it covers emergency info."""
    if not text:
        return False
    lowered = text.lower()
    if any(word in lowered for word in _EMERGENCY_KEYWORDS):
        return True
    return bool(_EMERGENCY_NUMBER_PATTERN.search(text))


def _ground_emergency_contacts(contacts, context: str) -> list:
    """Keep only contacts whose number appears in the live search context."""
    if not contacts:
        return []
    haystack = re.sub(r"[^\d]", "", context or "")
    if not haystack:
        return []
    grounded = []
    for contact in contacts:
        digits = re.sub(r"[^\d]", "", contact.number or "")
        if digits and digits in haystack:
            grounded.append(contact)
    return grounded


async def _search(query: str, label: str, **options) -> str:
    """Run one live search without letting a failure break the planning run."""
    try:
        results = await tavily_mcp_search(query, cache_ttl_hours=168, **options)
        return str(results) if results else ""
    except Exception as search_err:
        print(f"[Essentials] {label} search unavailable ({search_err}).")
        return ""


async def research_essentials(state: TripState) -> dict:
    """Research phrases, etiquette, cash, connectivity, safety, and emergency contacts."""
    intent = state.get("intent") or {}
    intent_type = intent.get("intent_type", "new_trip")

    # Component-only edits and itinerary edits are for an established trip and
    # keep its researched block. Re-running the live search and the synthesis
    # call on every edit made edits slower than a full new plan.
    if not intent.get("needs_itinerary", True):
        return {}

    existing = state.get("essentials_data") or (state.get("plan") or {}).get("essentials")
    if intent_type != "new_trip" and existing:
        return {"essentials_data": existing}

    destination = state.get("destination") or state.get("query", "")
    origin = state.get("origin") or intent.get("origin") or ""
    refinement = intent.get("refinement_summary") or "Balanced first-time visitor"

    # Essentials depend on the destination, so reuse a recent generated block
    # instead of paying for a search and the synthesis call again.
    cached = await get_cached_essentials(destination)
    if cached:
        print(f"[Essentials] Cache hit for '{destination}'.")
        return {
            "essentials_data": cached,
            "llm_calls": count_llm_calls(0),
        }

    combined_query = (
        f"{destination} travel phrases etiquette souvenirs cash connectivity "
        "transit card SIM safety scams local tips and official emergency phone "
        "numbers police ambulance fire embassy"
    )
    research_context = await _search(combined_query, "Essentials", search_depth="fast")
    if not _has_emergency_signal(research_context):
        # Single-query dilution is rare but possible; only then pay for the
        # dedicated emergency-number search and append it to the research text.
        emergency_context = await _search(
            f"official emergency phone numbers {destination} police ambulance fire embassy",
            "Emergency",
            search_depth="fast",
        )
        if emergency_context:
            research_context = (
                f"{research_context}\n\nEmergency contact search:\n{emergency_context}"
                if research_context
                else emergency_context
            )

    try:
        structured_llm = get_structured_llm(
            Essentials,
            max_tokens=LLM_MAX_TOKENS_ESSENTIALS,
        )
        prompt = ESSENTIALS_PROMPT.format(
            destination=destination,
            origin=origin or "Unspecified",
            refinement_context=refinement,
            research_context=research_context or "No live research was available.",
        )
        result: Essentials = await structured_llm.ainvoke([
            SystemMessage(
                content=(
                    "You are an expert local travel researcher. Produce practical, "
                    "destination-specific essentials grounded in the live research."
                )
            ),
            HumanMessage(content=prompt),
        ])
    except Exception as research_err:
        print(f"[Essentials] Research failed ({research_err}). Preserving prior essentials if any.")
        # A failed lookup for a brand-new destination must not leak the previous trip's block.
        if existing and intent_type != "new_trip":
            return {"essentials_data": existing}
        return {"essentials_data": None}

    result.emergency = _ground_emergency_contacts(result.emergency, research_context)
    if not result.emergency:
        result.emergency_note = (
            "Emergency numbers could not be verified from live sources. "
            "Confirm them locally on arrival."
        )
    result.researched_on = datetime.now(timezone.utc).date().isoformat()

    model_dict = result.model_dump()
    await set_cached_essentials(destination, model_dict)
    return {
        "essentials_data": model_dict,
        "llm_calls": count_llm_calls(1),
    }

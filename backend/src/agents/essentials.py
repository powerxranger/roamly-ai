"""Researches destination essentials in parallel with the other research steps."""

import asyncio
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
    # keep its researched block. Re-running two live searches and the long
    # synthesis call on every edit made edits slower than a full new plan.
    if not intent.get("needs_itinerary", True):
        return {}

    existing = state.get("essentials_data") or (state.get("plan") or {}).get("essentials")
    if intent_type != "new_trip" and existing:
        return {"essentials_data": existing}

    destination = state.get("destination") or state.get("query", "")
    origin = state.get("origin") or intent.get("origin") or ""
    refinement = intent.get("refinement_summary") or "Balanced first-time visitor"

    # Essentials depend on the destination, so reuse a recent generated block
    # instead of paying for two searches and the synthesis call again.
    cached = await get_cached_essentials(destination)
    if cached:
        print(f"[Essentials] Cache hit for '{destination}'.")
        return {
            "essentials_data": cached,
            "llm_calls": count_llm_calls(0),
        }

    practical_context, emergency_context = await asyncio.gather(
        _search(
            f"{destination} travel phrases etiquette souvenirs cash connectivity "
            "transit card SIM safety scams local tips",
            "Practical",
            search_depth="fast",
        ),
        _search(
            f"official emergency phone numbers {destination} police ambulance fire embassy",
            "Emergency",
            search_depth="fast",
        ),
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
            practical_context=practical_context or "No live practical research was available.",
            emergency_context=emergency_context or "No live emergency-contact research was available.",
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

    result.emergency = _ground_emergency_contacts(result.emergency, emergency_context)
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

"""Typed Pydantic domain models for Roamly AI.
Eliminates regex and string scraping across the entire agentic pipeline.
"""

from datetime import date, timedelta
from typing import Literal, Optional, get_args
from pydantic import BaseModel, Field, field_validator, model_validator


class Intent(BaseModel):
    """Semantic intent classification produced by the Router Agent."""

    intent_type: Literal[
        "new_trip",
        "edit_itinerary",
        "change_hotels",
        "change_transit",
        "question",
        "off_topic",
        "needs_details",
        "infeasible",
    ] = Field(
        default="new_trip",
        description="Categorization of user request.",
    )
    destination: Optional[str] = Field(
        default="",
        description="The primary target destination as a concrete place name (for example a city, or a multi-city route). Leave empty if out of scope or unspecified.",
    )
    origin: Optional[str] = Field(
        default=None,
        description="The departure city or origin if specified by the user. None if unspecified.",
    )
    arrival_city: Optional[str] = Field(
        default=None,
        description="City where the trip starts (the first city of a multi-city route, or the single destination city).",
    )
    return_city: Optional[str] = Field(
        default=None,
        description="Last city of the trip where the traveler flies home from, with a practical commercial airport (the final airport city or nearest gateway for multi-city routes, or the destination city for round trips).",
    )
    primary_city: str = Field(
        default="",
        description="The primary single city or municipality for weather forecast querying.",
    )
    duration_days: Optional[int] = Field(
        default=None,
        description="Trip duration in days, set ONLY when explicitly stated or implied (e.g. 3 for 'weekend', 7 for 'a week', 10 for '10 days') or computable as inclusive days from a concrete date range (e.g. 'April 10-16' -> 7). None when duration is missing or only a vague month/season is given.",
    )
    travel_dates: Optional[str] = Field(
        default=None,
        description="Explicit travel dates, timeline, month, or season if specified by the user (e.g. 'next weekend', 'Dec 20 to Dec 25', 'December', 'in summer'). None if unspecified.",
    )
    travel_start_date: Optional[str] = Field(
        default=None,
        description="First day of the trip as an ISO date (YYYY-MM-DD) when concrete calendar dates can be determined; null for vague months, seasons, or unspecified timing.",
    )
    travel_end_date: Optional[str] = Field(
        default=None,
        description="Last day of the trip as an ISO date (YYYY-MM-DD) when concrete calendar dates can be determined; null for vague months, seasons, or unspecified timing.",
    )
    timeline_precision: Literal["exact", "month", "season", "unspecified"] = Field(
        default="unspecified",
        description=(
            "How specific the travel timing is: 'exact' for concrete calendar dates or "
            "near-term relative dates (e.g. 'May 10 to May 15', 'Dec 20-25', 'tomorrow', "
            "'this weekend', 'next Friday'); 'month' for a named month or part of a month "
            "(e.g. 'in April', 'late March', 'July 2027'); 'season' for a season or "
            "multi-month span (e.g. 'late spring', 'winter', 'monsoon season'); "
            "'unspecified' when no timing is given or the wording is only a trip length or "
            "vague filler (e.g. '3-day weekend', 'a week', 'soon')."
        ),
    )
    currency_code: Optional[str] = Field(
        default=None,
        description=(
            "ISO 4217 currency code to quote prices in for this trip (e.g. 'USD', "
            "'AUD', 'GBP', 'EUR', 'JPY', 'SGD', 'INR'), or null if it cannot be "
            "inferred. Use the currency the traveler names, or their origin country's "
            "usual currency when no currency is named."
        ),
    )
    needs_flights: bool = Field(
        default=False,
        description="True if flight research is needed.",
    )
    needs_hotels: bool = Field(
        default=False,
        description="True if hotel research or updating is needed.",
    )
    needs_weather: bool = Field(
        default=False,
        description="True if climate / packing intel is needed.",
    )
    needs_itinerary: bool = Field(
        default=True,
        description="True if day-by-day itinerary needs generation or updating.",
    )
    stay_style: Literal["budget", "mid_range", "luxury", "unspecified"] = Field(
        default="unspecified",
        description=(
            "Accommodation tier requested by the traveler: 'budget' (hostels, "
            "backpacking, strict low budget), 'mid_range' (comfortable, boutique, "
            "balanced budget), 'luxury' (luxury, honeymoon, five-star, upscale), or "
            "'unspecified' when no tier or budget style is given."
        ),
    )
    traveler_count: Optional[int] = Field(
        default=None,
        description=(
            "Number of travelers when explicitly stated or clearly implied by the request "
            "(e.g. 'couple' -> 2, 'solo' -> 1, 'family of four' -> 4, 'two friends' -> 2); "
            "null when unknown."
        ),
    )
    one_way: bool = Field(
        default=False,
        description=(
            "True when the traveler asks for a one-way trip with no return journey "
            "(e.g. 'one-way', 'one way only', 'no return flight', 'one-way ticket'). "
            "False for round trips, multi-city trips that fly home, and unspecified trips. "
            "Preserve the established trip's one-way flag on follow-ups unless the traveler "
            "changes it or starts a new trip."
        ),
    )
    budget_amount: Optional[float] = Field(
        default=None,
        description=(
            "Numeric trip budget cap in the trip currency when the traveler states a concrete "
            "budget (e.g. 'about $2,800 total' -> 2800, '₹1,20,000' -> 120000); null when no "
            "concrete trip budget is given or only a nightly/per-activity price is mentioned."
        ),
    )
    budget_scope: Literal["total", "per_person", "unspecified"] = Field(
        default="unspecified",
        description=(
            "'total' when the stated budget covers the whole party, 'per_person' when it is "
            "per traveler, or 'unspecified' when an amount is given without a clear scope."
        ),
    )
    refinement_summary: str = Field(
        default="",
        description="Semantic description of requested adjustments.",
    )
    flight_search_query: Optional[str] = Field(
        default=None,
        description="Targeted 3 to 8 word search query for flights, trains, road routes, or local transit passes if needs_flights is true. None otherwise.",
    )
    hotel_search_query: Optional[str] = Field(
        default=None,
        description="Targeted 3 to 8 word search query for accommodations matching traveler budget and style if needs_hotels is true. None otherwise.",
    )

    @field_validator("destination", mode="before")
    @classmethod
    def coerce_destination(cls, v):
        return "" if v is None else str(v).strip()

    @field_validator("travel_start_date", "travel_end_date", mode="before")
    @classmethod
    def coerce_iso_date(cls, v):
        if v is None:
            return None
        text = str(v).strip()
        if not text:
            return None
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            return None

    @field_validator("timeline_precision", mode="before")
    @classmethod
    def coerce_timeline_precision(cls, v):
        text = str(v or "").strip().lower().replace("-", "_").replace(" ", "_")
        aliases = {
            "exact_date": "exact",
            "dates": "exact",
            "date": "exact",
            "exact_dates": "exact",
            "month_only": "month",
            "monthly": "month",
            "seasonal": "season",
        }
        text = aliases.get(text, text)
        return text if text in {"exact", "month", "season", "unspecified"} else "unspecified"

    @field_validator(
        "needs_flights",
        "needs_hotels",
        "needs_weather",
        "needs_itinerary",
        "one_way",
        mode="before",
    )
    @classmethod
    def coerce_intent_flags(cls, v):
        if v is None or v == "":
            return False
        if isinstance(v, str):
            return v.strip().lower() in {"1", "true", "yes", "on"}
        return bool(v)

    @field_validator("duration_days", mode="before")
    @classmethod
    def coerce_duration_days(cls, v):
        if v is None or v == "":
            return None
        try:
            days = int(float(v))
        except (TypeError, ValueError):
            return None
        return days if 1 <= days <= 365 else None

    @model_validator(mode="after")
    def align_intent_dates_and_duration(self):
        start = date.fromisoformat(self.travel_start_date) if self.travel_start_date else None
        end = date.fromisoformat(self.travel_end_date) if self.travel_end_date else None
        if start and end and start > end:
            start, end = end, start
        if start and not end and self.duration_days:
            end = start + timedelta(days=self.duration_days - 1)
        if start and end and self.duration_days is None:
            self.duration_days = (end - start).days + 1
        self.travel_start_date = start.isoformat() if start else None
        self.travel_end_date = end.isoformat() if end else None
        return self

    @field_validator("stay_style", mode="before")
    @classmethod
    def coerce_stay_style(cls, v):
        if v is None:
            return "unspecified"
        text = str(v).strip().lower().replace("-", "_").replace(" ", "_")
        return text if text in {"budget", "mid_range", "luxury", "unspecified"} else "unspecified"

    @field_validator("budget_scope", mode="before")
    @classmethod
    def coerce_budget_scope(cls, v):
        if v is None:
            return "unspecified"
        text = str(v).strip().lower().replace("-", "_").replace(" ", "_")
        return text if text in {"total", "per_person", "unspecified"} else "unspecified"

    @field_validator("budget_amount", mode="before")
    @classmethod
    def coerce_budget_amount(cls, v):
        if v is None or v == "":
            return None
        if isinstance(v, str):
            cleaned = v.replace(",", "").strip()
            try:
                return float(cleaned)
            except ValueError:
                return None
        return v

    @field_validator("traveler_count", mode="before")
    @classmethod
    def coerce_traveler_count(cls, v):
        if v is None or v == "":
            return None
        try:
            count = int(float(v))
        except (TypeError, ValueError):
            return None
        return count if count > 0 else None

    @field_validator("primary_city", "refinement_summary", mode="before")
    @classmethod
    def coerce_required_strings(cls, v):
        # DeepSeek's JSON mode sometimes returns null for these string fields.
        # Treat that as "not specified" instead of failing schema validation
        # and needlessly falling back to the next provider.
        return "" if v is None else str(v).strip()

    @field_validator("currency_code", mode="before")
    @classmethod
    def coerce_currency_code(cls, v):
        if v is None:
            return None
        code = str(v).strip().upper()
        return code if len(code) == 3 and code.isalpha() else None

    @field_validator("arrival_city", "return_city", mode="before")
    @classmethod
    def coerce_route_cities(cls, v):
        if v is None:
            return None
        text = str(v).strip()
        return text or None


class TransitOption(BaseModel):
    """Details for an alternative travel medium like train, car, or road bus."""

    mode: str = Field(..., description="Transport mode: e.g. 'Train', 'Road / Drive', 'Flight', 'Bus'")
    duration: Optional[str] = Field(default=None, description="Travel duration, e.g. '3h 45m'")
    fare_range: Optional[str] = Field(default=None, description="Estimated fare in local or requested currency, e.g. '$35 - $60' or '₹900 - ₹1,800'")
    operators: Optional[list[str]] = Field(default_factory=list, description="Key train names, bus operators, or highway names (e.g. ['Eurostar', 'Shinkansen', 'Vande Bharat Express', 'Amtrak'])")
    terminals: Optional[list[str]] = Field(default_factory=list, description="Departure and arrival stations or hubs")
    details: Optional[str] = Field(default=None, description="Practical travel guidance, distance, or route tips")

    @field_validator("operators", "terminals", mode="before")
    @classmethod
    def coerce_transit_lists(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [v.strip()] if v.strip() else []
        return v


class TransitInfo(BaseModel):
    """Structured multi-modal transit intelligence (flights, trains, and road/driving)."""

    origin: Optional[str] = Field(default=None, description="Departure location or hub city/town")
    destination: Optional[str] = Field(default=None, description="Arrival destination city/town")
    route_type: Optional[str] = Field(
        default=None,
        description="Type of route, e.g. 'Short Regional Route', 'Domestic Direct', 'Connecting Flight', or 'Flight + Ground Transfer'",
    )
    primary_mode: Optional[str] = Field(
        default=None,
        description="Single dominant recommended mode of transit: 'Flight', 'Train', 'Road / Drive', or 'Local Transit'. Do not use 'Multi-modal' here; describe combined journeys in mode_summary.",
    )
    mode_summary: Optional[str] = Field(
        default=None,
        description="Short plain-language door-to-door summary, e.g. 'Flight to the gateway city + 4-5 hr drive' or 'Direct train'. Never use the word 'multi-modal'.",
    )
    mode_recommendation: Optional[str] = Field(
        default=None,
        description="Clear rationale explaining why the recommended mode is best for this specific route distance and convenience",
    )
    departure_airport: Optional[str] = Field(
        default=None,
        description="Serving commercial departure airport (e.g. 'JFK', 'LHR', 'DEL', or nearest regional airport if origin has no commercial airport)",
    )
    arrival_airport: Optional[str] = Field(
        default=None,
        description="Serving commercial arrival airport (e.g. 'HND', 'CDG', 'BLR', or nearest regional airport if destination has no commercial airport)",
    )
    return_city: Optional[str] = Field(
        default=None,
        description="City the traveler flies home from at the end of the trip (the router's flight-home city when flying is viable).",
    )
    origin_to_airport_transit: Optional[str] = Field(
        default=None,
        description="Ground transit from origin city to departure airport when flying (e.g. 'Heathrow Express ~15 mins' or 'Cab or shuttle to nearest regional airport (~35 km, 45 mins)')",
    )
    airport_to_destination_transit: Optional[str] = Field(
        default=None,
        description="Ground transit from arrival airport to destination city when flying (e.g. 'Leonardo Express train ~32 mins to Roma Termini, €14; taxi ~50 mins')",
    )
    duration: Optional[str] = Field(default=None, description="Typical flight duration, e.g. '2h 45m direct', or null if flying is not recommended")
    fare_range: Optional[str] = Field(default=None, description="Estimated airfare range in local or requested currency, e.g. '$450 - $700' or '₹12,000 - ₹18,000'")
    airlines: Optional[list[str]] = Field(default_factory=list, description="Top airlines operating route, or empty list if flying is not viable")
    airports: Optional[list[str]] = Field(default_factory=list, description="Primary airport codes/names, or empty list if not applicable")
    train_option: Optional[TransitOption] = Field(
        default=None,
        description="Train / Rail alternative if viable (duration, train names, fare, stations)",
    )
    road_option: Optional[TransitOption] = Field(
        default=None,
        description="Road / Drive / Bus alternative if viable (duration, highway route, cab/bus fare estimate, distance)",
    )
    season_tips: Optional[str] = Field(default=None, description="Booking tips and seasonal advice")
    summary: str = Field(default="", description="Executive route and transit summary")
    source: Optional[str] = Field(
        default=None,
        description="Data provenance: 'live_search' when grounded in live web results, or 'model_knowledge' when using general model knowledge after a search fallback.",
    )

    @field_validator("airlines", "airports", mode="before")
    @classmethod
    def coerce_flight_lists(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [v.strip()] if v.strip() else []
        return v


HotelTier = Literal["Luxury", "Boutique", "Value", "Recommended", "General"]


class Hotel(BaseModel):
    """Structured accommodation recommendation emitted by Hotel Agent."""

    name: str = Field(..., description="Hotel name")
    tier: HotelTier = Field(
        default="General",
        description="Accommodation tier: 'Luxury', 'Boutique', 'Value', 'Recommended', or 'General' fallback",
    )
    city: Optional[str] = Field(
        default=None,
        description="City or base this stay belongs to on a multi-city trip; None for single-city stays.",
    )
    nights: Optional[int] = Field(
        default=None,
        description="Planned nights at this base city on a multi-city trip; None otherwise.",
    )
    price_range: Optional[str] = Field(default=None, description="Estimated nightly rate in local or requested currency, e.g. '$150/night' or '₹10,000/night'")
    location: Optional[str] = Field(default=None, description="Neighborhood or area")
    amenities: Optional[list[str]] = Field(default_factory=list, description="Key amenities")
    description: str = Field(default="", description="Hotel summary")
    source: Optional[str] = Field(
        default=None,
        description="Data provenance: 'live_search' when grounded in live web results, or 'model_knowledge' when using general model knowledge after a search fallback.",
    )

    @field_validator("tier", mode="before")
    @classmethod
    def coerce_tier(cls, v):
        if not v:
            return "General"
        text = str(v).strip().title()
        allowed = {"Luxury", "Boutique", "Value", "Recommended", "General"}
        return text if text in allowed else "Recommended"

    @field_validator("city", mode="before")
    @classmethod
    def coerce_city(cls, v):
        if v is None:
            return None
        text = str(v).strip()
        return text or None

    @field_validator("nights", mode="before")
    @classmethod
    def coerce_nights(cls, v):
        if v is None or v == "":
            return None
        try:
            nights = int(v)
        except (TypeError, ValueError):
            return None
        return nights if nights > 0 else None

    @field_validator("amenities", mode="before")
    @classmethod
    def coerce_amenities(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [v.strip()] if v.strip() else []
        return v


class HotelList(BaseModel):
    """Wrapper for Hotel Agent structured output."""

    hotels: Optional[list[Hotel]] = Field(default_factory=list, description="Recommended hotel options")

    @field_validator("hotels", mode="before")
    @classmethod
    def coerce_hotels(cls, v):
        return [] if v is None else v


class TourPhrase(BaseModel):
    """A useful local phrase with pronunciation and usage context."""

    local: str = Field(..., description="Phrase in the local language and script")
    english: str = Field(..., description="English meaning")
    pronunciation: Optional[str] = Field(default=None, description="Simple phonetic pronunciation for an English speaker")
    usage: Optional[str] = Field(default=None, description="One short note on when to use the phrase")


class Souvenir(BaseModel):
    """A local souvenir or specialty worth buying."""

    item: str = Field(..., description="Souvenir or local specialty")
    where_to_buy: Optional[str] = Field(default=None, description="Neighborhood, market, or shop type")
    note: Optional[str] = Field(default=None, description="Why it is special or an approximate price")


class CashGuidance(BaseModel):
    """Practical cash and payment guidance for the destination."""

    currency: Optional[str] = Field(default=None, description="Local currency name and code, e.g. 'Japanese yen (JPY)'")
    daily_range: Optional[str] = Field(default=None, description="Typical cash needed per person per day, as a range in the local currency")
    card_acceptance: Optional[str] = Field(default=None, description="One sentence on where cards work and where cash is still needed")
    notes: Optional[list[str]] = Field(default_factory=list, description="2 short ATM, tipping, or cash-safety notes")

    @field_validator("notes", mode="before")
    @classmethod
    def coerce_notes(cls, v):
        return [] if v is None else v


class ConnectivityGuidance(BaseModel):
    """Practical connectivity and local-transport guidance."""

    sim_and_esim: Optional[str] = Field(default=None, description="Where to buy a local SIM or whether an eSIM works")
    plugs_and_voltage: Optional[str] = Field(default=None, description="Plug type, voltage, and adapter advice")
    transit_card: Optional[str] = Field(default=None, description="Local transit card or pass worth buying")
    useful_apps: Optional[list[str]] = Field(default_factory=list, description="4 useful local transport, translation, or payment apps")

    @field_validator("useful_apps", mode="before")
    @classmethod
    def coerce_apps(cls, v):
        return [] if v is None else v


class EmergencyContact(BaseModel):
    """An emergency contact grounded in live search results."""

    label: str = Field(..., description="Service name, e.g. 'Police', 'Ambulance', or 'Embassy'")
    number: str = Field(..., description="Emergency phone number")
    note: Optional[str] = Field(default=None, description="Coverage or usage note")
    source: Optional[str] = Field(default=None, description="Official source URL or site name for the number")


class Essentials(BaseModel):
    """Destination know-how generated by the planner from live research."""

    country_code: str = Field(
        default="",
        description="ISO 3166-1 alpha-2 country code for the primary destination, e.g. 'JP', 'FR', 'IN'.",
    )
    phrases: Optional[list[TourPhrase]] = Field(default_factory=list, description="8 essential local phrases")
    etiquette: Optional[list[str]] = Field(default_factory=list, description="4 destination-specific etiquette or tipping tips")
    souvenirs: Optional[list[Souvenir]] = Field(default_factory=list, description="4 local souvenirs worth buying")
    cash: CashGuidance = Field(default_factory=CashGuidance, description="Cash and payment guidance")
    connectivity: ConnectivityGuidance = Field(default_factory=ConnectivityGuidance, description="SIM, plugs, transit cards, and useful apps")
    safety: Optional[list[str]] = Field(default_factory=list, description="4 practical safety and scam-awareness notes")
    emergency: Optional[list[EmergencyContact]] = Field(default_factory=list, description="2 to 4 emergency contacts grounded in live search results")
    emergency_note: str = Field(default="", description="One-line note telling the traveler to verify the numbers locally")
    researched_on: str = Field(default="", description="ISO date the live research was refreshed")
    source: Optional[str] = Field(default=None, description="Data provenance: 'live_search' or 'model_knowledge'")

    @field_validator("country_code", mode="before")
    @classmethod
    def coerce_country_code(cls, v):
        code = "" if v is None else str(v).strip().upper()
        return code if len(code) == 2 and code.isalpha() else ""

    @field_validator("cash", "connectivity", mode="before")
    @classmethod
    def coerce_guidance_objects(cls, v):
        return {} if v is None else v

    @field_validator("phrases", "etiquette", "souvenirs", "safety", "emergency", mode="before")
    @classmethod
    def coerce_essentials_lists(cls, v):
        return [] if v is None else v


ImageKind = Literal["destination", "landmark", "food", "market", "hotel", "none"]
IMAGE_KINDS = frozenset(get_args(ImageKind))


class ImageIntent(BaseModel):
    """Optional visual subject emitted alongside an answer or plan update."""

    image_query: Optional[str] = Field(
        default=None,
        description="A short, concrete visual subject, such as a place, landmark, dish, market, or property. None when the answer has no clear visual subject.",
    )
    image_kind: ImageKind = Field(
        default="none",
        description="Visual subject category: destination, landmark, food, market, hotel, or none.",
    )

    @field_validator("image_kind", mode="before")
    @classmethod
    def coerce_image_kind(cls, v):
        kind = str(v or "").strip().lower()
        return kind if kind in IMAGE_KINDS else "none"

    @field_validator("image_query", mode="before")
    @classmethod
    def coerce_image_query(cls, v):
        if v is None:
            return None

        text = " ".join(str(v).split())
        if not text or len(text) > 60 or "?" in text:
            return None
        return text

    @model_validator(mode="after")
    def clear_query_without_kind(self):
        if self.image_kind == "none":
            self.image_query = None
        return self


class ItineraryDay(BaseModel):
    """Structured day schedule emitted directly by Itinerary Agent."""

    day_number: int = Field(..., description="Day index (1, 2, 3...)")
    title: str = Field(..., description="Day theme, e.g. 'Historic Asakusa & Ueno Gardens'")
    morning: Optional[str] = Field(default=None, description="Morning exploration and landmarks")
    afternoon: Optional[str] = Field(default=None, description="Afternoon cultural activity or scenic district")
    evening: Optional[str] = Field(default=None, description="Dinner recommendation or evening event")
    highlights: Optional[list[str]] = Field(default_factory=list, description="Key bulleted highlights")

    @field_validator("highlights", mode="before")
    @classmethod
    def coerce_highlights(cls, v):
        return [] if v is None else v


class BudgetItem(BaseModel):
    """One component of the itinerary's itemized budget."""

    category: Literal[
        "transport",
        "stays",
        "food",
        "local_transport",
        "activities",
        "buffer",
        "other",
    ] = Field(description="Budget component type; lodging must use 'stays'.")
    label: str = Field(description="Short human label, e.g. 'flights', 'stays', 'food', 'buffer'.")
    amount: float = Field(ge=0, description="Component amount in the trip currency on the budget basis.")

    @field_validator("category", mode="before")
    @classmethod
    def coerce_category(cls, v):
        text = str(v or "").strip().lower().replace("&", "and").replace("-", " ").replace("_", " ")
        text = " ".join(text.split())
        if text in {"stays", "stay", "lodging", "hotel", "hotels", "accommodation", "accommodations", "room", "rooms"}:
            return "stays"
        if text in {"transport", "transportation", "flights", "flight", "airfare", "train", "intercity transport"}:
            return "transport"
        if text in {"food", "meals", "dining", "food and drink"}:
            return "food"
        if text in {"local transport", "local transit", "transit", "local transport / transit"}:
            return "local_transport"
        if text in {"activities", "activity", "attractions", "entrance fees", "tours"}:
            return "activities"
        if text in {"buffer", "contingency", "emergency fund", "miscellaneous buffer"}:
            return "buffer"
        return "other"

    @field_validator("label", mode="before")
    @classmethod
    def coerce_label(cls, v):
        return "" if v is None else str(v).strip()

    @field_validator("amount", mode="before")
    @classmethod
    def coerce_amount(cls, v):
        if isinstance(v, str):
            cleaned = v.replace(",", "").strip()
            try:
                return float(cleaned)
            except ValueError:
                return v
        return v


class Itinerary(ImageIntent):
    """Wrapper for Itinerary Agent structured output combining daily schedule and executive synthesis."""

    destination: Optional[str] = Field(
        default="",
        description="Actual route or place this itinerary covers (the requested cities or destination city). Never a question, instruction, or full user sentence.",
    )
    destination_title: Optional[str] = Field(
        default="",
        description=(
            "Broad display title for the plan: country or region for multi-city trips, "
            "or city/region for a single-area trip. Never a concatenation of route cities."
        ),
    )
    duration_days: Optional[int] = Field(default=None, description="Total days in the itinerary")
    summary: Optional[str] = Field(default="", description="2 clear paragraphs covering transit, daily highlights, and key activities")
    estimated_budget: Optional[str] = Field(
        default=None,
        description="Legacy fallback only; the system formats estimated_budget deterministically from budget_items and listed stays.",
    )
    budget_basis: Optional[str] = Field(
        default=None,
        description="Short basis label for the budget, e.g. 'Total for 2 travelers' or 'Per person'.",
    )
    budget_scope: Literal["total", "per_person"] = Field(
        default="total",
        description=(
            "Whether budget_items amounts are the whole-party total ('total') or per traveler "
            "('per_person'); mirror the budget basis the traveler used."
        ),
    )
    stay_choice: Optional[str] = Field(
        default=None,
        description=(
            "For a single-city plan with several hotel options, the exact name of the option "
            "priced in budget_items; leave null for multi-city plans."
        ),
    )
    budget_items: Optional[list[BudgetItem]] = Field(
        default_factory=list,
        description="Itemized budget components in the trip currency; include exactly one 'stays' item.",
    )
    recommendations: Optional[list[str]] = Field(default_factory=list, description="3 to 4 practical travel tips")
    followup_suggestions: Optional[list[str]] = Field(
        default_factory=list,
        description="3 concrete, destination-specific follow-up prompts written strictly in the traveler's voice as first-person requests (e.g. a local food or neighborhood question, a schedule adjustment or day trip, and a stay or transit preference)",
    )
    days: Optional[list[ItineraryDay]] = Field(default_factory=list, description="Ordered daily schedule")

    @field_validator("destination", mode="before")
    @classmethod
    def coerce_destination(cls, v):
        return "" if v is None else str(v).strip()

    @field_validator("days", mode="before")
    @classmethod
    def coerce_days(cls, v):
        return [] if v is None else v

    @field_validator("recommendations", "followup_suggestions", "budget_items", mode="before")
    @classmethod
    def coerce_plan_lists(cls, v):
        return [] if v is None else v

    @field_validator("budget_scope", mode="before")
    @classmethod
    def coerce_plan_budget_scope(cls, v):
        if v is None:
            return "total"
        text = str(v).strip().lower().replace("-", "_").replace(" ", "_")
        return "per_person" if text == "per_person" else "total"

    @field_validator("stay_choice", mode="before")
    @classmethod
    def coerce_stay_choice(cls, v):
        if v is None:
            return None
        text = str(v).strip()
        return text or None


class Weather(BaseModel):
    """Structured climate and packing recommendations."""

    timeline: Optional[str] = Field(default=None, description="The travel timeline or season evaluated")
    current_conditions: Optional[str] = Field(
        default=None,
        description="One short phrase (max ~12 words) on typical conditions, with no disclaimers",
    )
    temperature: Optional[str] = Field(
        default=None,
        description="ONE compact temperature range in Celsius, e.g. '18°C - 25°C'. No parenthetical labels, commentary, or semicolon-separated seasonal ranges.",
    )
    forecast_summary: Optional[str] = Field(
        default=None,
        description="One concise travel-window guidance sentence (max ~20 words)",
    )
    packing_list: Optional[list[str]] = Field(
        default_factory=list,
        description="4 to 6 short packing items (2 to 6 words each) with no parenthetical explanations",
    )
    source: Optional[str] = Field(default=None, description="Data source: 'openweather', 'live_search', or 'general_guidance'")

    @field_validator("packing_list", mode="before")
    @classmethod
    def coerce_packing_list(cls, v):
        return [] if v is None else v


class TripPlan(BaseModel):
    """Unified structured travel plan delivered directly to client (Zero regex required)."""

    destination_title: str = Field(
        ...,
        description="Broad destination header: country/region for multi-city plans, city/region for single-area plans.",
    )
    origin: Optional[str] = Field(default=None, description="Departure origin if specified")
    travel_dates: Optional[str] = Field(
        default=None,
        description="User-specified travel dates or season, e.g. 'Dec 20 to Dec 25' or 'next weekend'",
    )
    travel_start_date: Optional[str] = Field(
        default=None,
        description="Concrete trip start date in ISO YYYY-MM-DD form when available; null for vague timing or legacy plans.",
    )
    travel_end_date: Optional[str] = Field(
        default=None,
        description="Concrete trip end date in ISO YYYY-MM-DD form when available; null for vague timing or legacy plans.",
    )
    duration_days: Optional[int] = Field(default=None, description="Trip length in days, e.g. 7")
    duration_label: str = Field(..., description="Duration label, e.g. '7 Days'")
    currency_code: Optional[str] = Field(default=None, description="ISO 4217 currency code for prices and budget amounts, e.g. 'USD', 'INR'")
    estimated_budget: Optional[str] = Field(
        default=None,
        description="Total budget estimate with its basis (party total vs per person) and a compact itemized breakdown that matches the listed transit and stays",
    )
    budget_scope: Optional[Literal["total", "per_person"]] = Field(
        default=None,
        description="Whether budget_items are whole-party totals or per traveler; None for legacy plans.",
    )
    budget_basis: Optional[str] = Field(
        default=None,
        description="Human basis label for the budget, e.g. 'Total for 2 travelers' or 'Per person'.",
    )
    budget_warning: Optional[str] = Field(
        default=None,
        description="Human warning when core costs still exceed the stated budget cap after trimming.",
    )
    traveler_count: Optional[int] = Field(
        default=None,
        description="Number of travelers for this trip when known; used for booking links and budget basis.",
    )
    one_way: bool = Field(
        default=False,
        description="True when the trip has no return journey (one-way flight/ticket); used to build one-way booking links.",
    )
    stay_choice: Optional[str] = Field(
        default=None,
        description="Name of the single-city hotel option priced in budget_items; None for multi-city plans.",
    )
    budget_items: Optional[list[BudgetItem]] = Field(
        default_factory=list,
        description="Reconciled itemized budget components in the trip currency.",
    )
    budget_notes: Optional[list[str]] = Field(
        default_factory=list,
        description="Plain-language arithmetic behind the reconciled budget lines (nights x nightly rate, travelers x per-person fare) so each total can be checked at a glance.",
    )
    overview_summary: str = Field(..., description="Trip overview summary")
    flights: TransitInfo = Field(default_factory=TransitInfo, description="Multi-modal transit plan across air, rail, and road")
    hotels: Optional[list[Hotel]] = Field(default_factory=list)
    itinerary_days: Optional[list[ItineraryDay]] = Field(default_factory=list)
    weather: Weather = Field(default_factory=Weather)
    recommendations: Optional[list[str]] = Field(default_factory=list)
    followup_suggestions: Optional[list[str]] = Field(default_factory=list, description="3 concrete, destination-specific follow-up prompts")
    essentials: Optional[Essentials] = Field(
        default=None,
        description="Destination know-how: phrases, etiquette, souvenirs, cash, and grounded emergency contacts",
    )

    @field_validator("hotels", "itinerary_days", "recommendations", "followup_suggestions", "budget_items", "budget_notes", mode="before")
    @classmethod
    def coerce_trip_plan_lists(cls, v):
        return [] if v is None else v


class Advice(ImageIntent):
    """Structured advice for a travel question."""

    answer: str = Field(..., description="Authentic, structured response with specific recommendations and tips in markdown format")
    followup_suggestions: Optional[list[str]] = Field(
        default_factory=list,
        description="2 to 3 concise, proactive follow-up prompts written strictly in the traveler's voice as first-person requests (e.g. a specific local food question or a schedule adjustment)",
    )

    @field_validator("answer", mode="before")
    @classmethod
    def require_answer(cls, v):
        text = "" if v is None else str(v).strip()
        if not text:
            raise ValueError("Advice answer cannot be empty")
        return text

    @field_validator("followup_suggestions", mode="before")
    @classmethod
    def coerce_followup_suggestions(cls, v):
        return [] if v is None else v

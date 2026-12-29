"""Shared internal status messages emitted by research agents.

These short assistant messages keep tool-like progress in graph state, not in
the user-visible transcript. Keeping the strings in one place prevents the
transcript filter from drifting when an agent's wording changes.
"""

FLIGHTS_STATUS_MESSAGE = "Flight recommendations generated"
HOTELS_STATUS_MESSAGE = "Hotel recommendations generated."
WEATHER_PRESERVED_MESSAGE = "Preserved existing weather data."
WEATHER_STATUS_PREFIX = "Weather intelligence fetched"

INTERNAL_STATUS_PREFIXES = (
    FLIGHTS_STATUS_MESSAGE,
    HOTELS_STATUS_MESSAGE,
    WEATHER_PRESERVED_MESSAGE,
    WEATHER_STATUS_PREFIX,
)

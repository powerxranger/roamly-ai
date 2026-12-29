import {
  ActiveTab,
  ParsedEssentials,
  ParsedFlightInfo,
  ParsedHotelItem,
  ParsedItineraryDay,
  ParsedTripPlan,
  ParsedWeatherInfo,
  TravelSuccessResponse,
} from '../types';

const hasText = (value?: string | null): boolean => Boolean(value && value.trim());

export function hasEssentialsContent(essentials: ParsedEssentials): boolean {
  return (
    essentials.phrases.length > 0 ||
    essentials.etiquette.length > 0 ||
    essentials.souvenirs.length > 0 ||
    Boolean(
      essentials.cash.currency ||
        essentials.cash.dailyRange ||
        essentials.cash.cardAcceptance ||
        essentials.cash.notes.length,
    ) ||
    Boolean(
      essentials.connectivity.simAndEsim ||
        essentials.connectivity.plugsAndVoltage ||
        essentials.connectivity.transitCard ||
        essentials.connectivity.usefulApps.length,
    ) ||
    essentials.safety.length > 0 ||
    essentials.emergency.length > 0
  );
}

export function hasItineraryContent(
  days: ParsedItineraryDay[],
  rawText?: string,
): boolean {
  return days.length > 0 || hasText(rawText);
}

export function hasTransitContent(flights: ParsedFlightInfo): boolean {
  return Boolean(
    flights.routeType ||
      flights.primaryMode ||
      flights.modeSummary ||
      flights.modeRecommendation ||
      flights.departureAirport ||
      flights.arrivalAirport ||
      flights.originToAirportTransit ||
      flights.airportToDestinationTransit ||
      flights.duration ||
      flights.fareRange ||
      flights.seasonTips ||
      (flights.airlines && flights.airlines.length > 0) ||
      (flights.airports && flights.airports.length > 0) ||
      flights.trainOption ||
      flights.roadOption ||
      hasText(flights.rawText),
  );
}

export function hasHotelsContent(hotels: ParsedHotelItem[]): boolean {
  return hotels.length > 0;
}

export function hasWeatherContent(weather: ParsedWeatherInfo): boolean {
  return Boolean(
    weather.currentConditions ||
      weather.temperature ||
      weather.forecastSummary ||
      (weather.packingList || []).length > 0,
  );
}

export type PlanSectionAvailability = Record<ActiveTab, boolean>;

/**
 * Which plan tabs actually have content from their research agent. A skipped
 * agent leaves an empty default section, so the UI should not offer a tab for
 * it. The overview is always available.
 */
export function getPlanSectionAvailability(
  plan: ParsedTripPlan,
  data?: Pick<TravelSuccessResponse, 'itinerary'>,
): PlanSectionAvailability {
  return {
    overview: true,
    itinerary: hasItineraryContent(plan.itineraryDays, data?.itinerary),
    flights: hasTransitContent(plan.flights),
    hotels: hasHotelsContent(plan.hotels),
    weather: hasWeatherContent(plan.weather),
    essentials: hasEssentialsContent(plan.essentials),
  };
}

import { ParsedFlightInfo, ParsedTripPlan } from '../types';

export type TransitQuickCardInput = Pick<ParsedTripPlan, 'origin' | 'destinationTitle'> & {
  flights: Pick<
    ParsedFlightInfo,
    | 'origin'
    | 'destination'
    | 'routeType'
    | 'primaryMode'
    | 'modeRecommendation'
    | 'departureAirport'
    | 'arrivalAirport'
    | 'duration'
    | 'airlines'
    | 'seasonTips'
  >;
};

/** Compact route + key facts for the overview transit card. */
export function transitQuickCard(plan: TransitQuickCardInput): {
  title: string;
  body: string;
} {
  const flights = plan.flights;
  const from = (flights.departureAirport || flights.origin || plan.origin || '').trim();
  const to = (flights.arrivalAirport || flights.destination || plan.destinationTitle || '').trim();
  const hasRoute = Boolean(from && to && from.toLowerCase() !== to.toLowerCase());
  const fallbackTitle =
    flights.duration || flights.primaryMode || flights.routeType || 'Transit Information';
  const facts = [
    flights.duration,
    flights.airlines && flights.airlines.length > 0 ? flights.airlines.slice(0, 3).join(', ') : '',
  ].filter((value): value is string => Boolean(value && value.trim()));
  const body =
    facts.join(' · ') ||
    flights.modeRecommendation ||
    flights.seasonTips ||
    flights.routeType ||
    '';

  return {
    title: hasRoute ? `${from} → ${to}` : fallbackTitle,
    body,
  };
}

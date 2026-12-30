import { ParsedFlightInfo, ParsedTripPlan } from '../types';
import { cleanPlaceLabel } from './format';

export type TransitQuickCardInput = Pick<ParsedTripPlan, 'origin' | 'destinationTitle'> & {
  flights: Pick<
    ParsedFlightInfo,
    | 'origin'
    | 'destination'
    | 'routeType'
    | 'primaryMode'
    | 'modeSummary'
    | 'modeRecommendation'
    | 'departureAirport'
    | 'arrivalAirport'
    | 'duration'
    | 'airlines'
    | 'seasonTips'
  >;
};

/**
 * Short fare preview for the overview highlight card. Keeps the first amount
 * and lets the transit tab carry the full breakdown.
 */
export function compactFareLabel(fare?: string | null): string {
  const text = (fare || '').replace(/\s+/g, ' ').trim();
  if (!text) return '';
  const amount = text.match(/(?:[A-Z]{3}\s*)?(?:[$\u20b9\u20ac\u00a3\u00a5]\s*)?\d[\d,]*(?:\.\d+)?/);
  if (!amount) return text;
  return `From ${amount[0].trim()}`;
}

/** Compact route + key facts for the overview transit card. */
export function transitQuickCard(plan: TransitQuickCardInput): {
  title: string;
  body: string;
} {
  const flights = plan.flights;
  const from = cleanPlaceLabel(flights.departureAirport || flights.origin || plan.origin || '');
  const to = cleanPlaceLabel(flights.arrivalAirport || flights.destination || plan.destinationTitle || '');
  const hasRoute = Boolean(from && to && from.toLowerCase() !== to.toLowerCase());
  const fallbackTitle =
    flights.duration || flights.primaryMode || flights.routeType || 'Transit Information';
  const samePlaceTitle = from && to && !hasRoute ? 'Local stay' : fallbackTitle;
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
    title: hasRoute ? `${from} → ${to}` : samePlaceTitle,
    body,
  };
}

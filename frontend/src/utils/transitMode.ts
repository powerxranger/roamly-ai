import { ParsedFlightInfo } from '../types';

type TransitModeInput = Pick<
  ParsedFlightInfo,
  | 'primaryMode'
  | 'modeSummary'
  | 'routeType'
  | 'modeRecommendation'
  | 'departureAirport'
  | 'arrivalAirport'
  | 'originToAirportTransit'
  | 'airportToDestinationTransit'
  | 'duration'
  | 'airlines'
  | 'roadOption'
  | 'trainOption'
>;

/**
 * Turn raw internal transit modes into labels a traveler can scan.
 *
 * New plans always provide a plain-language modeSummary from the backend.
 * Legacy multi-modal plans (saved before modeSummary existed) are mapped to
 * concrete wording using only structured option fields, never free-text regex.
 */
export function formatTransitMode(flights: TransitModeInput): string {
  const summary = (flights.modeSummary || '').trim();
  if (summary && !/multi[\s-]*modal/i.test(summary)) {
    return summary;
  }

  const raw = (flights.primaryMode || '').trim();
  const lower = raw.toLowerCase();
  const route = (flights.routeType || '').toLowerCase();
  const combined = `${lower} ${route}`;

  const isLegacyMultiModal =
    /multi[\s-]*modal|mixed/.test(combined) ||
    (!raw && /\b(flight|air)\b/.test(route) && Boolean(flights.airportToDestinationTransit));

  if (isLegacyMultiModal) {
    const hasFlight = Boolean(
      flights.departureAirport ||
        flights.arrivalAirport ||
        flights.duration ||
        (flights.airlines && flights.airlines.length > 0) ||
        /\b(flight|flying|air)\b/.test(combined)
    );

    if (hasFlight) {
      if (flights.trainOption && !flights.roadOption) return 'Flight + train';
      if (flights.roadOption && !flights.trainOption) return 'Flight + road transfer';
      if (flights.trainOption || flights.roadOption) return 'Flight + ground transfer';
      return 'Flight + transfer';
    }

    if (flights.trainOption) {
      if (flights.roadOption) return 'Train + road transfer';
      return 'Train';
    }
  }

  switch (lower) {
    case 'flight':
    case 'plane':
      return 'Flight';
    case 'train':
    case 'rail':
      return 'Train';
    case 'road / drive':
    case 'road':
    case 'drive':
    case 'car':
    case 'bus':
      return 'Road trip';
    case 'local transit':
    case 'local':
      return 'Local transit';
    default:
      return raw || flights.routeType || flights.duration || '';
  }
}

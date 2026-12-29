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

export type CanonicalTransitMode =
  | 'flight'
  | 'train'
  | 'road'
  | 'local'
  | 'bus'
  | 'other';

/** Normalize legacy/case variants of primary_mode for rendering decisions. */
export function canonicalTransitMode(value?: string | null): CanonicalTransitMode {
  const text = String(value || '').trim().toLowerCase().replace(/[_-]+/g, ' ').replace(/\s+/g, ' ');
  if (text === 'flight' || text === 'plane' || text === 'air') return 'flight';
  if (text === 'train' || text === 'rail' || text === 'railway') return 'train';
  if (['road', 'road / drive', 'road drive', 'road trip', 'drive', 'driving', 'car', 'cab'].includes(text)) {
    return 'road';
  }
  if (['local transit', 'local', 'metro', 'subway', 'tram'].includes(text)) return 'local';
  if (text === 'bus') return 'bus';
  return 'other';
}

const isLegacyMultiModalLabel = (value: string): boolean => {
  const text = value.toLowerCase();
  return (
    text.includes('multi-modal') ||
    text.includes('multi modal') ||
    text.includes('multimodal') ||
    text.includes('mixed')
  );
};

/** A raw internal summary label; do not reject valid plain-language summaries
 * that happen to contain words like "mixed taxi/bus transfer". */
const isRawInternalSummary = (value: string): boolean => {
  const text = value.toLowerCase().trim();
  return (
    text.includes('multi-modal') ||
    text.includes('multi modal') ||
    text.includes('multimodal')
  );
};

/**
 * Turn raw internal transit modes into labels a traveler can scan.
 *
 * New plans always provide a plain-language modeSummary from the backend.
 * Legacy multi-modal plans (saved before modeSummary existed) are mapped to
 * concrete wording using only structured option fields and simple enum checks.
 */
export function formatTransitMode(flights: TransitModeInput): string {
  const summary = (flights.modeSummary || '').trim();
  if (summary && !isRawInternalSummary(summary)) {
    return summary;
  }

  const raw = (flights.primaryMode || '').trim();
  const lower = raw.toLowerCase();
  const route = (flights.routeType || '').toLowerCase();
  const combined = `${lower} ${route}`;

  const isLegacyMultiModal =
    isLegacyMultiModalLabel(combined) ||
    (!raw && route.includes('flight') && Boolean(flights.airportToDestinationTransit));

  if (isLegacyMultiModal) {
    const hasFlight = Boolean(
      flights.departureAirport ||
        flights.arrivalAirport ||
        flights.duration ||
        (flights.airlines && flights.airlines.length > 0) ||
        lower === 'flight' ||
        lower === 'plane' ||
        route.includes('flight')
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
    if (flights.roadOption) return 'Road trip';
    return 'Ground transfer';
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

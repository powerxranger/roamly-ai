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

const TRAIN_WORDS = /\b(train|rail|railway|metro|shinkansen|subway)\b/i;
const ROAD_WORDS = /\b(cab|taxi|bus|drive|driving|car|road|jeep|shuttle|van|coach)\b/i;

const inferGroundTransfer = (flights: TransitModeInput): string => {
  const transferText = [
    flights.airportToDestinationTransit,
    flights.originToAirportTransit,
  ]
    .filter(Boolean)
    .join(' ');

  const hasTrain = TRAIN_WORDS.test(transferText);
  const hasRoad = ROAD_WORDS.test(transferText);

  if (hasTrain && hasRoad) return 'ground transfer';
  if (hasRoad) return 'road transfer';
  if (hasTrain) return 'train';
  if (transferText.trim()) return 'ground transfer';
  return '';
};

/**
 * Turn raw internal transit modes into labels a traveler can scan.
 * Legacy multi-modal plans become concrete combinations such as
 * "Flight + road transfer" instead of exposing the "Multi-modal" jargon.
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

  const isMultiModal =
    /multi[\s-]*modal|mixed/.test(combined) ||
    (!raw && /\b(flight|air)\b/.test(route) && Boolean(flights.airportToDestinationTransit));

  if (isMultiModal) {
    const hasFlight = Boolean(
      flights.departureAirport ||
        flights.arrivalAirport ||
        flights.duration ||
        (flights.airlines && flights.airlines.length > 0) ||
        /\b(flight|flying|air)\b/.test(combined)
    );
    const ground = inferGroundTransfer(flights);

    if (hasFlight) {
      if (ground && ground !== 'ground transfer') {
        return `Flight + ${ground}`;
      }
      if (ground === 'ground transfer') {
        return 'Flight + ground transfer';
      }
      if (/\broad\b/.test(route)) {
        return 'Flight + road transfer';
      }
      if (/\b(train|rail|railway)\b/.test(route)) {
        return 'Flight + train';
      }
      return 'Flight + transfer';
    }

    if (flights.trainOption) {
      if (ground && ground !== 'train' && ground !== 'ground transfer') {
        return `Train + ${ground}`;
      }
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

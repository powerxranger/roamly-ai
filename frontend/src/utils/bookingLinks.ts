import { ParsedFlightInfo, ParsedTripPlan } from '../types';

/**
 * Deterministic booking deep links.
 *
 * The backend never has to call a booking API: we translate the structured trip
 * plan into the same public search URLs a traveller would open by hand. New
 * plans carry structured ISO travel_start_date/travel_end_date values; the
 * legacy ISO-only parser below is only a fallback for older saved plans.
 */

export interface BookingLink {
  id: string;
  provider: string;
  label: string;
  url: string;
}

export interface TravelDateRange {
  /** ISO date (YYYY-MM-DD) */
  checkIn?: string;
  /** ISO date (YYYY-MM-DD) */
  checkOut?: string;
}

export interface FlightBookingInput {
  origin?: string | null;
  destination?: string | null;
  departureAirport?: string | null;
  arrivalAirport?: string | null;
  returnCity?: string | null;
  airports?: string[] | null;
  primaryMode?: string | null;
  duration?: string | null;
  fareRange?: string | null;
  airlines?: string[] | null;
  travelDates?: string | null;
  travelStartDate?: string | null;
  travelEndDate?: string | null;
  travelerCount?: number | null;
  oneWay?: boolean | null;
}

export interface HotelBookingInput {
  destination: string;
  hotelName?: string | null;
  travelDates?: string | null;
  travelStartDate?: string | null;
  travelEndDate?: string | null;
  /** Fallback stay length when only a check-in date is known. */
  nights?: number | null;
  adults?: number;
}

const GROUND_PRIMARY_MODES = new Set(['Train', 'Road', 'Road / Drive', 'Bus', 'Local Transit']);

const pad = (value: number) => String(value).padStart(2, '0');

const validIsoDate = (value?: string | null): string | undefined => {
  const text = (value || '').trim();
  const match = text.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/);
  if (!match) return undefined;
  const [year, month, day] = [Number(match[1]), Number(match[2]), Number(match[3])];
  const date = new Date(Date.UTC(year, month - 1, day));
  if (
    date.getUTCFullYear() !== year ||
    date.getUTCMonth() !== month - 1 ||
    date.getUTCDate() !== day
  ) {
    return undefined;
  }
  return `${year}-${pad(month)}-${pad(day)}`;
};

const addDays = (isoDate: string, days: number): string => {
  const date = new Date(`${isoDate}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
};

/** Skyscanner uses YYMMDD in its dated flight paths. */
const toSkyscannerDate = (isoDate: string): string => isoDate.slice(2).replace(/-/g, '');

/**
 * Legacy fallback: pull ISO dates out of free-text travel_dates saved before
 * structured dates existed (e.g. "2026-12-20 to 2026-12-25"). Month-name text
 * and vague seasons return an empty range instead of being regex-guessed.
 */
export function parseTravelDates(raw?: string | null): TravelDateRange {
  const matches = (raw || '').match(/\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b/g) || [];
  const valid = matches
    .map(validIsoDate)
    .filter((value): value is string => Boolean(value));
  if (valid.length >= 2) return { checkIn: valid[0], checkOut: valid[1] };
  if (valid.length === 1) return { checkIn: valid[0] };
  return {};
}

const resolveDateRange = (input: {
  travelStartDate?: string | null;
  travelEndDate?: string | null;
  travelDates?: string | null;
}): TravelDateRange => {
  const checkIn = validIsoDate(input.travelStartDate);
  const checkOut = validIsoDate(input.travelEndDate);
  if (checkIn || checkOut) return { checkIn, checkOut };
  return parseTravelDates(input.travelDates);
};

/** Extract an IATA code from strings like "DEL", "HND", or "Haneda (HND)". */
export function toIataCode(value?: string | null): string | undefined {
  if (!value) return undefined;

  const parenthesized = value.match(/\(([A-Za-z]{3})\)/);
  if (parenthesized) return parenthesized[1].toUpperCase();

  const trimmed = value.trim();
  if (/^[A-Za-z]{3}$/.test(trimmed)) return trimmed.toUpperCase();

  // "AAA - Airport Name" (require an uppercase code so normal words are ignored).
  const leading = trimmed.match(/^([A-Z]{3})\b/);
  if (leading) return leading[1];

  return undefined;
}

const cleanPlace = (value?: string | null): string =>
  (value || '')
    .replace(/\s*\(local\)\s*$/i, '')
    .replace(/\s+/g, ' ')
    .trim();

const samePlace = (a: string, b: string): boolean =>
  a.toLowerCase().replace(/[^a-z0-9]/g, '') === b.toLowerCase().replace(/[^a-z0-9]/g, '');

const resolveStayRange = (range: TravelDateRange, nights?: number | null): TravelDateRange => {
  if (range.checkIn && !range.checkOut && nights && nights > 0) {
    return { ...range, checkOut: addDays(range.checkIn, nights) };
  }
  return range;
};

const skyscannerFlightUrl = (
  fromCode: string,
  toCode: string,
  range: TravelDateRange,
  adults = 1,
  oneWay = false
): string => {
  const base = `https://www.skyscanner.com/transport/flights/${fromCode.toLowerCase()}/${toCode.toLowerCase()}/`;
  if (oneWay) {
    if (range.checkIn) {
      return `${base}${toSkyscannerDate(range.checkIn)}/?adultsv2=${adults}&cabinclass=economy&rtn=0`;
    }
    return `${base}?adultsv2=${adults}&cabinclass=economy&rtn=0`;
  }
  if (range.checkIn && range.checkOut) {
    return `${base}${toSkyscannerDate(range.checkIn)}/${toSkyscannerDate(range.checkOut)}/?adultsv2=${adults}&cabinclass=economy&rtn=1`;
  }
  return base;
};

const kayakFlightUrl = (
  fromCode: string,
  toCode: string,
  range: TravelDateRange,
  options: { oneWay?: boolean; returnCode?: string } = {}
): string => {
  if (options.oneWay) {
    let url = `https://www.kayak.com/flights/${fromCode}-${toCode}`;
    if (range.checkIn) url += `/${range.checkIn}`;
    return `${url}?sort=bestflight_a`;
  }
  if (options.returnCode && options.returnCode !== toCode) {
    let url = `https://www.kayak.com/flights/${fromCode}-${toCode}/${options.returnCode}-${fromCode}`;
    if (range.checkIn) url += `/${range.checkIn}`;
    if (range.checkIn && range.checkOut) url += `/${range.checkOut}`;
    return `${url}?sort=bestflight_a`;
  }
  let url = `https://www.kayak.com/flights/${fromCode}-${toCode}`;
  if (range.checkIn) url += `/${range.checkIn}`;
  if (range.checkIn && range.checkOut) url += `/${range.checkOut}`;
  return `${url}?sort=bestflight_a`;
};

/** Booking links for a flight route, or an empty list for ground-only trips. */
export function buildFlightBookingLinks(input: FlightBookingInput): BookingLink[] {
  const origin = cleanPlace(input.origin);
  const destination = cleanPlace(input.destination);
  const departureAirport = cleanPlace(input.departureAirport);
  const arrivalAirport = cleanPlace(input.arrivalAirport);
  const primaryMode = (input.primaryMode || '').trim();

  const hasFlightSignal = Boolean(
    input.duration ||
      input.fareRange ||
      departureAirport ||
      arrivalAirport ||
      (input.airlines && input.airlines.length > 0)
  );
  const groundOnly =
    GROUND_PRIMARY_MODES.has(primaryMode) && !input.duration && !departureAirport && !arrivalAirport;

  if (!hasFlightSignal || groundOnly) return [];
  if (origin && destination && samePlace(origin, destination)) return [];

  const fromPlace = departureAirport || origin;
  const toPlace = arrivalAirport || destination;
  if (!fromPlace || !toPlace) return [];

  const codes = (input.airports || [])
    .map(toIataCode)
    .filter((code): code is string => Boolean(code));
  const fromCode = toIataCode(departureAirport) || codes[0];
  const toCode = toIataCode(arrivalAirport) || codes[1];
  const oneWay = Boolean(input.oneWay);
  // A third distinct airport code means an open-jaw itinerary (fly into one
  // city and home from another). If older/partial plans omit that code but
  // still name a different return city, keep the open-jaw split using the city.
  const airportReturnCode =
    !oneWay && codes.length >= 3 && codes[2] !== fromCode && codes[2] !== toCode
      ? codes[2]
      : undefined;
  const returnCity = cleanPlace(input.returnCity);
  const returnCityDiffers =
    !oneWay &&
    Boolean(returnCity) &&
    Boolean(destination) &&
    !samePlace(returnCity, destination) &&
    (!origin || !samePlace(returnCity, origin));
  const returnPlace =
    airportReturnCode || (returnCityDiffers ? returnCity : undefined);
  const returnCode = airportReturnCode || toIataCode(returnPlace);
  const returnLabel = returnCode || returnPlace || '';
  const openJaw = Boolean(returnPlace);
  const range = resolveDateRange(input);
  const searchRange = oneWay ? { checkIn: range.checkIn } : range;
  const adults =
    Number.isInteger(input.travelerCount) && (input.travelerCount || 0) > 0
      ? Number(input.travelerCount)
      : 1;
  const dateText =
    (input.travelDates || '').trim() ||
    [range.checkIn, range.checkOut].filter(Boolean).join(' to ');
  const fromLabel = fromCode || fromPlace;
  const toLabel = toCode || toPlace;
  const dateSuffix = (isoDate?: string): string => {
    if (isoDate) return ` on ${isoDate}`;
    return dateText ? ` in ${dateText}` : '';
  };
  const links: BookingLink[] = [];

  if (openJaw) {
    // Google Flights' natural-language search does not parse open-jaw
    // phrases and drops back to its homepage. Link each one-way leg instead.
    links.push({
      id: 'google-flights-outbound',
      provider: 'Google Flights (outbound)',
      label: 'Search outbound flight on Google Flights',
      url: `https://www.google.com/travel/flights?q=${encodeURIComponent(
        `one-way flights from ${fromLabel} to ${toLabel}${dateSuffix(range.checkIn)}`
      )}`,
    });
    links.push({
      id: 'google-flights-return',
      provider: 'Google Flights (return)',
      label: 'Search return flight on Google Flights',
      url: `https://www.google.com/travel/flights?q=${encodeURIComponent(
        `one-way flights from ${returnLabel} to ${fromLabel}${dateSuffix(range.checkOut)}`
      )}`,
    });
  } else {
    let query: string;
    if (oneWay) {
      query = `one-way flights from ${fromLabel} to ${toLabel}${dateSuffix(range.checkIn)}`;
    } else {
      const tripDates =
        range.checkIn && range.checkOut
          ? ` on ${range.checkIn} through ${range.checkOut}`
          : range.checkIn
            ? ` on ${range.checkIn}`
            : dateText
              ? ` in ${dateText}`
              : '';
      query = `flights from ${fromLabel} to ${toLabel}${tripDates}`;
    }
    links.push({
      id: 'google-flights',
      provider: 'Google Flights',
      label: oneWay
        ? 'Compare one-way on Google Flights'
        : 'Compare on Google Flights',
      url: `https://www.google.com/travel/flights?q=${encodeURIComponent(query)}`,
    });
  }

  if (fromCode && toCode) {
    if (!openJaw) {
      links.push({
        id: 'skyscanner',
        provider: 'Skyscanner',
        label: 'Check Skyscanner',
        url: skyscannerFlightUrl(fromCode, toCode, searchRange, adults, oneWay),
      });
    }
    // Kayak's multi-city path needs both dates; without them it redirects to
    // an error page, while the per-leg Google links still work flexibly.
    if (!openJaw || (returnCode && range.checkIn && range.checkOut)) {
      links.push({
        id: 'kayak',
        provider: 'Kayak',
        label: openJaw ? 'Search multi-city on Kayak' : 'Search Kayak',
        url: kayakFlightUrl(fromCode, toCode, range, { oneWay, returnCode }),
      });
    }
  }

  return links;
}

/** Booking links for a destination, optionally narrowed to one hotel. */
export function buildHotelBookingLinks(input: HotelBookingInput): BookingLink[] {
  const destination = cleanPlace(input.destination);
  if (!destination) return [];

  const hotelName = cleanPlace(input.hotelName);
  const range = resolveStayRange(resolveDateRange(input), input.nights);
  const adults = Math.max(1, input.adults ?? 2);
  const searchTerm = hotelName ? `${hotelName}, ${destination}` : destination;

  const bookingParams = new URLSearchParams({
    ss: searchTerm,
    group_adults: String(adults),
    no_rooms: '1',
    group_children: '0',
  });
  if (range.checkIn) bookingParams.set('checkin', range.checkIn);
  if (range.checkOut) bookingParams.set('checkout', range.checkOut);

  const links: BookingLink[] = [
    {
      id: 'booking',
      provider: 'Booking.com',
      label: hotelName ? 'Check rates on Booking.com' : 'Search on Booking.com',
      url: `https://www.booking.com/searchresults.html?${bookingParams.toString()}`,
    },
  ];

  if (hotelName) {
    links.push({
      id: 'google-hotels',
      provider: 'Google Hotels',
      label: 'Compare on Google Hotels',
      url: `https://www.google.com/travel/search?q=${encodeURIComponent(searchTerm)}`,
    });
  }

  if (!hotelName) {
    links.push({
      id: 'airbnb',
      provider: 'Airbnb',
      label: 'Browse Airbnb homes',
      url: `https://www.airbnb.com/s/${encodeURIComponent(destination)}/homes`,
    });

    if (range.checkIn && range.checkOut) {
      links.push({
        id: 'kayak',
        provider: 'Kayak',
        label: 'Compare on Kayak',
        url: `https://www.kayak.com/hotels/${encodeURIComponent(destination)}/${range.checkIn}/${range.checkOut}/${adults}adults?sort=price_a`,
      });
    }
  }

  return links;
}

/** Nights inferred from a day-by-day plan (a 7-day trip is usually 6 nights). */
export function nightsFromPlan(plan: ParsedTripPlan): number | undefined {
  const days = plan.itineraryDays?.length || 0;
  if (days > 1) return days - 1;
  if (plan.durationDays && plan.durationDays > 1) return plan.durationDays - 1;
  return undefined;
}

/** Convenience wrapper used by the trip header. */
export function buildPlanBookingLinks(plan: ParsedTripPlan): {
  flights: BookingLink[];
  stays: BookingLink[];
} {
  return {
    flights: buildFlightBookingLinks({
      origin: plan.flights.origin || plan.origin,
      destination: plan.flights.destination || plan.destinationTitle,
      departureAirport: plan.flights.departureAirport,
      arrivalAirport: plan.flights.arrivalAirport,
      returnCity: plan.flights.returnCity,
      airports: plan.flights.airports,
      primaryMode: plan.flights.primaryMode,
      duration: plan.flights.duration,
      fareRange: plan.flights.fareRange,
      airlines: plan.flights.airlines,
      travelDates: plan.travelDates,
      travelStartDate: plan.travelStartDate,
      travelEndDate: plan.travelEndDate,
      travelerCount: plan.travelerCount,
      oneWay: plan.oneWay,
    }),
    stays: buildHotelBookingLinks({
      destination: plan.destinationTitle,
      travelDates: plan.travelDates,
      travelStartDate: plan.travelStartDate,
      travelEndDate: plan.travelEndDate,
      nights: nightsFromPlan(plan),
      adults: plan.travelerCount && plan.travelerCount > 0 ? plan.travelerCount : undefined,
    }),
  };
}

/** Convenience wrapper for the transit card, which already has parsed flights. */
export function buildFlightLinksForPlan(
  flights: ParsedFlightInfo,
  plan: Pick<
    ParsedTripPlan,
    'origin' | 'destinationTitle' | 'travelDates' | 'travelStartDate' | 'travelEndDate' | 'travelerCount' | 'oneWay'
  >
): BookingLink[] {
  return buildFlightBookingLinks({
    origin: flights.origin || plan.origin,
    destination: flights.destination || plan.destinationTitle,
    departureAirport: flights.departureAirport,
    arrivalAirport: flights.arrivalAirport,
    returnCity: flights.returnCity,
    airports: flights.airports,
    primaryMode: flights.primaryMode,
    duration: flights.duration,
    fareRange: flights.fareRange,
    airlines: flights.airlines,
    travelDates: plan.travelDates,
    travelStartDate: plan.travelStartDate,
    travelEndDate: plan.travelEndDate,
    travelerCount: plan.travelerCount,
    oneWay: plan.oneWay,
  });
}

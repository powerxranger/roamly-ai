import { ParsedFlightInfo, ParsedTripPlan } from '../types';

/**
 * Deterministic booking deep links.
 *
 * The backend never has to call a booking API: we translate the structured trip
 * plan into the same public search URLs a traveller would open by hand. This
 * mirrors the booking shortcuts used by the TravelBrain and awesome-llm-apps
 * reference projects, but adds trip dates and IATA codes when the plan has them.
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
  airports?: string[] | null;
  primaryMode?: string | null;
  duration?: string | null;
  fareRange?: string | null;
  airlines?: string[] | null;
  travelDates?: string | null;
}

export interface HotelBookingInput {
  destination: string;
  hotelName?: string | null;
  travelDates?: string | null;
  /** Fallback stay length when only a check-in date is known. */
  nights?: number | null;
  adults?: number;
}

const MONTH_PATTERN =
  'jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?';

const MONTH_INDEX: Record<string, number> = {
  jan: 0,
  feb: 1,
  mar: 2,
  apr: 3,
  may: 4,
  jun: 5,
  jul: 6,
  aug: 7,
  sep: 8,
  oct: 9,
  nov: 10,
  dec: 11,
};

const GROUND_PRIMARY_MODES = new Set(['Train', 'Road', 'Road / Drive', 'Bus', 'Local Transit']);

const pad = (value: number) => String(value).padStart(2, '0');

const monthIndex = (value: string): number | undefined => MONTH_INDEX[value.slice(0, 3).toLowerCase()];

const isValidDate = (year: number, month: number, day: number): boolean => {
  const date = new Date(Date.UTC(year, month, day));
  return (
    date.getUTCFullYear() === year &&
    date.getUTCMonth() === month &&
    date.getUTCDate() === day
  );
};

const toIso = (year: number, month: number, day: number): string =>
  `${year}-${pad(month + 1)}-${pad(day)}`;

const addDays = (isoDate: string, days: number): string => {
  const date = new Date(`${isoDate}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
};

/** Skyscanner uses YYMMDD in its dated flight paths. */
const toSkyscannerDate = (isoDate: string): string => isoDate.slice(2).replace(/-/g, '');

const resolveYear = (text: string, month: number, day: number): number => {
  const explicitYear = text.match(/\b(20\d{2})\b/);
  if (explicitYear) return Number(explicitYear[1]);

  const now = new Date();
  const year = now.getUTCFullYear();
  const candidate = Date.UTC(year, month, day);
  const today = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  return candidate < today ? year + 1 : year;
};

/**
 * Parse the free-text `travel_dates` the router extracted, e.g.
 * "2026-12-20 to 2026-12-25", "Dec 20 to Dec 25", "20-25 December 2026".
 * Returns an empty object when the text is vague ("next weekend", "summer").
 */
export function parseTravelDates(raw?: string | null): TravelDateRange {
  const text = (raw || '').replace(/\s+/g, ' ').trim();
  if (!text) return {};

  // Normalise YYYY/MM/DD before checking for ISO dates.
  const isoText = text.replace(/\b(\d{4})\/(\d{1,2})\/(\d{1,2})\b/g, (_, year, month, day) =>
    `${year}-${pad(Number(month))}-${pad(Number(day))}`
  );

  const isoMatches = isoText.match(/\b\d{4}-\d{2}-\d{2}\b/g);
  if (isoMatches) {
    const valid = isoMatches.filter((value) => {
      const [year, month, day] = value.split('-').map(Number);
      return isValidDate(year, month - 1, day);
    });
    if (valid.length >= 2) return { checkIn: valid[0], checkOut: valid[1] };
    if (valid.length === 1) return { checkIn: valid[0] };
    return {};
  }

  // Years and commas between the two dates ("Dec 20, 2026 to Dec 25, 2026")
  // otherwise break the range pattern. Parse the days separately.
  const workingText = text
    .replace(/\b(?:19|20)\d{2}\b/g, ' ')
    .replace(/,/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();

  // "December 20 to 25", "Dec 20 to Dec 25", "Dec 20-25"
  const monthFirst = new RegExp(
    `\\b(${MONTH_PATTERN})\\s+(\\d{1,2})(?!\\d)(?:\\s*(?:-|–|—|to|until|through)\\s*(?:(${MONTH_PATTERN})\\s+)?(\\d{1,2})(?!\\d))?`,
    'i'
  );
  const monthFirstMatch = workingText.match(monthFirst);
  if (monthFirstMatch) {
    const firstMonth = monthIndex(monthFirstMatch[1]);
    const firstDay = Number(monthFirstMatch[2]);
    if (firstMonth !== undefined && isValidDate(2000, firstMonth, firstDay)) {
      const firstYear = resolveYear(text, firstMonth, firstDay);
      const checkIn = toIso(firstYear, firstMonth, firstDay);

      if (monthFirstMatch[4]) {
        const secondDay = Number(monthFirstMatch[4]);
        let secondMonth =
          monthFirstMatch[3] !== undefined ? monthIndex(monthFirstMatch[3]) : firstMonth;
        let secondYear = firstYear;

        if (secondMonth === undefined) return { checkIn };

        if (monthFirstMatch[3] === undefined && secondDay < firstDay) {
          // "Dec 30 to 2" means the following month.
          secondMonth += 1;
          if (secondMonth > 11) {
            secondMonth = 0;
            secondYear += 1;
          }
        } else if (monthFirstMatch[3] !== undefined && secondMonth < firstMonth) {
          secondYear += 1;
        }

        if (isValidDate(secondYear, secondMonth, secondDay)) {
          return {
            checkIn,
            checkOut: toIso(secondYear, secondMonth, secondDay),
          };
        }
      }

      return { checkIn };
    }
  }

  // "20-25 December 2026", "20 to 25 Dec"
  const dayFirst = new RegExp(
    `\\b(\\d{1,2})(?!\\d)\\s*(?:-|–|—|to|until|through)\\s*(\\d{1,2})(?!\\d)\\s+(${MONTH_PATTERN})\\b`,
    'i'
  );
  const dayFirstMatch = workingText.match(dayFirst);
  if (dayFirstMatch) {
    const month = monthIndex(dayFirstMatch[3]);
    const firstDay = Number(dayFirstMatch[1]);
    const secondDay = Number(dayFirstMatch[2]);
    if (
      month !== undefined &&
      isValidDate(2000, month, firstDay) &&
      isValidDate(2000, month, secondDay)
    ) {
      const year = resolveYear(text, month, firstDay);
      return {
        checkIn: toIso(year, month, firstDay),
        checkOut: toIso(year, month, secondDay),
      };
    }
  }

  // "20 December to 25 December"
  const dayFirstRepeatedMonth = new RegExp(
    `\\b(\\d{1,2})(?!\\d)\\s+(${MONTH_PATTERN})\\s*(?:-|–|—|to|until|through)\\s*(\\d{1,2})(?!\\d)\\s+(${MONTH_PATTERN})\\b`,
    'i'
  );
  const repeatedMonthMatch = workingText.match(dayFirstRepeatedMonth);
  if (repeatedMonthMatch) {
    const firstMonth = monthIndex(repeatedMonthMatch[2]);
    const secondMonth = monthIndex(repeatedMonthMatch[4]);
    const firstDay = Number(repeatedMonthMatch[1]);
    const secondDay = Number(repeatedMonthMatch[3]);
    if (
      firstMonth !== undefined &&
      secondMonth !== undefined &&
      isValidDate(2000, firstMonth, firstDay) &&
      isValidDate(2000, secondMonth, secondDay)
    ) {
      const firstYear = resolveYear(text, firstMonth, firstDay);
      const secondYear = secondMonth < firstMonth ? firstYear + 1 : firstYear;
      return {
        checkIn: toIso(firstYear, firstMonth, firstDay),
        checkOut: toIso(secondYear, secondMonth, secondDay),
      };
    }
  }

  // A lone "20 December" is enough for a check-in date.
  const dayMonth = new RegExp(`\\b(\\d{1,2})(?!\\d)\\s+(${MONTH_PATTERN})\\b`, 'i');
  const dayMonthMatch = workingText.match(dayMonth);
  if (dayMonthMatch) {
    const month = monthIndex(dayMonthMatch[2]);
    const day = Number(dayMonthMatch[1]);
    if (month !== undefined && isValidDate(2000, month, day)) {
      return { checkIn: toIso(resolveYear(text, month, day), month, day) };
    }
  }

  return {};
}

/** Extract an IATA code from strings like "DEL", "HND", or "Haneda (HND)". */
export function toIataCode(value?: string | null): string | undefined {
  if (!value) return undefined;

  const parenthesized = value.match(/\(([A-Za-z]{3})\)/);
  if (parenthesized) return parenthesized[1].toUpperCase();

  const trimmed = value.trim();
  if (/^[A-Za-z]{3}$/.test(trimmed)) return trimmed.toUpperCase();

  // "DEL - Indira Gandhi International" (avoid capitalised city words like "New").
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

const resolveStayRange = (
  travelDates?: string | null,
  nights?: number | null
): TravelDateRange => {
  const range = parseTravelDates(travelDates);
  if (range.checkIn && !range.checkOut && nights && nights > 0) {
    return { ...range, checkOut: addDays(range.checkIn, nights) };
  }
  return range;
};

const skyscannerFlightUrl = (
  fromCode: string,
  toCode: string,
  range: TravelDateRange
): string => {
  const base = `https://www.skyscanner.com/transport/flights/${fromCode.toLowerCase()}/${toCode.toLowerCase()}/`;
  if (range.checkIn && range.checkOut) {
    return `${base}${toSkyscannerDate(range.checkIn)}/${toSkyscannerDate(range.checkOut)}/?adultsv2=1&cabinclass=economy&rtn=1`;
  }
  return base;
};

const kayakFlightUrl = (
  fromCode: string,
  toCode: string,
  range: TravelDateRange
): string => {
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

  const dateText = (input.travelDates || '').trim();
  const query = `flights from ${fromCode || fromPlace} to ${toCode || toPlace}${
    dateText ? ` ${dateText}` : ''
  }`;

  const links: BookingLink[] = [
    {
      id: 'google-flights',
      provider: 'Google Flights',
      label: 'Compare on Google Flights',
      url: `https://www.google.com/travel/flights?q=${encodeURIComponent(query)}`,
    },
  ];

  const range = parseTravelDates(input.travelDates);
  if (fromCode && toCode) {
    links.push({
      id: 'skyscanner',
      provider: 'Skyscanner',
      label: 'Check Skyscanner',
      url: skyscannerFlightUrl(fromCode, toCode, range),
    });
    links.push({
      id: 'kayak',
      provider: 'Kayak',
      label: 'Search Kayak',
      url: kayakFlightUrl(fromCode, toCode, range),
    });
  }

  return links;
}

/** Booking links for a destination, optionally narrowed to one hotel. */
export function buildHotelBookingLinks(input: HotelBookingInput): BookingLink[] {
  const destination = cleanPlace(input.destination);
  if (!destination) return [];

  const hotelName = cleanPlace(input.hotelName);
  const range = resolveStayRange(input.travelDates, input.nights);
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
  return days > 1 ? days - 1 : undefined;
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
      airports: plan.flights.airports,
      primaryMode: plan.flights.primaryMode,
      duration: plan.flights.duration,
      fareRange: plan.flights.fareRange,
      airlines: plan.flights.airlines,
      travelDates: plan.travelDates,
    }),
    stays: buildHotelBookingLinks({
      destination: plan.destinationTitle,
      travelDates: plan.travelDates,
      nights: nightsFromPlan(plan),
    }),
  };
}

/** Convenience wrapper for the transit card, which already has parsed flights. */
export function buildFlightLinksForPlan(
  flights: ParsedFlightInfo,
  plan: Pick<ParsedTripPlan, 'origin' | 'destinationTitle' | 'travelDates'>
): BookingLink[] {
  return buildFlightBookingLinks({
    origin: flights.origin || plan.origin,
    destination: flights.destination || plan.destinationTitle,
    departureAirport: flights.departureAirport,
    arrivalAirport: flights.arrivalAirport,
    airports: flights.airports,
    primaryMode: flights.primaryMode,
    duration: flights.duration,
    fareRange: flights.fareRange,
    airlines: flights.airlines,
    travelDates: plan.travelDates,
  });
}

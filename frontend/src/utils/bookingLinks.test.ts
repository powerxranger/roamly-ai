import { describe, expect, it } from 'vitest';

import {
  buildFlightBookingLinks,
  buildHotelBookingLinks,
  buildPlanBookingLinks,
  nightsFromPlan,
  parseTravelDates,
  toIataCode,
} from './bookingLinks';
import { ParsedTripPlan } from '../types';

const flight = {
  origin: 'Delhi',
  destination: 'Tokyo',
  departureAirport: 'Indira Gandhi International (DEL)',
  arrivalAirport: 'Haneda (HND)',
  airports: ['DEL', 'HND'],
  primaryMode: 'Flight',
  duration: '7h 30m direct',
  fareRange: '₹40,000 - ₹55,000',
  airlines: ['Air India', 'ANA'],
};

describe('parseTravelDates legacy fallback', () => {
  it('parses ISO date ranges', () => {
    expect(parseTravelDates('2026-12-20 to 2026-12-25')).toEqual({
      checkIn: '2026-12-20',
      checkOut: '2026-12-25',
    });
  });

  it('parses YYYY/MM/DD dates', () => {
    expect(parseTravelDates('2026/12/20 to 2026/12/25')).toEqual({
      checkIn: '2026-12-20',
      checkOut: '2026-12-25',
    });
  });

  it('does not regex-guess month names or vague seasons', () => {
    expect(parseTravelDates('Dec 20 to Dec 25, 2026')).toEqual({});
    expect(parseTravelDates('next weekend')).toEqual({});
    expect(parseTravelDates('summer')).toEqual({});
  });
});

describe('toIataCode', () => {
  it('extracts codes from airport labels', () => {
    expect(toIataCode('Indira Gandhi International (DEL)')).toBe('DEL');
    expect(toIataCode('HND')).toBe('HND');
    expect(toIataCode('HND - Tokyo Haneda')).toBe('HND');
  });

  it('does not mistake city names for codes', () => {
    expect(toIataCode('New York')).toBeUndefined();
    expect(toIataCode('Tokyo')).toBeUndefined();
  });
});

describe('buildFlightBookingLinks', () => {
  it('uses structured ISO dates for dated flight links', () => {
    const links = buildFlightBookingLinks({
      ...flight,
      travelDates: 'Dec 20 to 25, 2026',
      travelStartDate: '2026-12-20',
      travelEndDate: '2026-12-25',
    });
    const byId = Object.fromEntries(links.map((link) => [link.id, link.url]));

    expect(links.map((link) => link.provider)).toEqual(['Google Flights', 'Skyscanner', 'Kayak']);
    expect(byId['google-flights']).toContain(
      'flights%20from%20DEL%20to%20HND%20on%202026-12-20%20through%202026-12-25'
    );
    expect(byId['skyscanner']).toBe(
      'https://www.skyscanner.com/transport/flights/del/hnd/261220/261225/?adultsv2=1&cabinclass=economy&rtn=1'
    );
    expect(byId['kayak']).toBe(
      'https://www.kayak.com/flights/DEL-HND/2026-12-20/2026-12-25?sort=bestflight_a'
    );
  });

  it('falls back to legacy ISO text when structured dates are missing', () => {
    const links = buildFlightBookingLinks({
      ...flight,
      travelDates: '2026-12-20 to 2026-12-25',
    });
    const kayak = links.find((link) => link.id === 'kayak');
    expect(kayak?.url).toContain('/2026-12-20/2026-12-25');
  });

  it('ignores invalid structured dates', () => {
    const links = buildFlightBookingLinks({
      ...flight,
      travelStartDate: 'not-a-date',
      travelEndDate: '2026-02-30',
    });
    const skyscanner = links.find((link) => link.id === 'skyscanner');
    expect(skyscanner?.url).not.toContain('?adultsv2');
  });

  it('skips flight links for a ground-only trip', () => {
    expect(
      buildFlightBookingLinks({
        ...flight,
        primaryMode: 'Train',
        duration: null,
        fareRange: null,
        departureAirport: null,
        arrivalAirport: null,
        airports: [],
        airlines: [],
      })
    ).toEqual([]);
  });

  it('skips flight links when origin and destination are the same city', () => {
    expect(
      buildFlightBookingLinks({
        ...flight,
        origin: 'Tokyo (Local)',
        destination: 'Tokyo',
      })
    ).toEqual([]);
  });
});

describe('one-way and open-jaw flight links', () => {
  it('builds one-way search links without a return date', () => {
    const links = buildFlightBookingLinks({
      origin: 'Delhi',
      destination: 'Goa',
      departureAirport: 'DEL',
      arrivalAirport: 'GOI',
      primaryMode: 'Flight',
      duration: '2h 40m',
      travelStartDate: '2027-03-15',
      travelEndDate: '2027-03-19',
      travelerCount: 2,
      oneWay: true,
    });
    const google = decodeURIComponent(links.find((l) => l.id === 'google-flights')!.url);
    expect(google).toContain('one-way flights from DEL to GOI on 2027-03-15');
    const sky = links.find((l) => l.id === 'skyscanner')!.url;
    expect(sky).toContain('/del/goi/270315/');
    expect(sky).toContain('rtn=0');
    expect(sky).toContain('adultsv2=2');
    expect(sky).not.toContain('270319');
    const kayak = links.find((l) => l.id === 'kayak')!.url;
    expect(kayak).toContain('/DEL-GOI/2027-03-15');
    expect(kayak).not.toContain('2027-03-19');
  });

  it('builds open-jaw links as two working one-way Google searches plus Kayak multi-city', () => {
    const links = buildFlightBookingLinks({
      origin: 'Boston',
      destination: 'Rome and Florence',
      departureAirport: 'BOS',
      arrivalAirport: 'FCO',
      airports: ['BOS', 'FCO', 'FLR'],
      primaryMode: 'Flight',
      duration: '8h 30m',
      travelStartDate: '2027-10-01',
      travelEndDate: '2027-10-07',
      travelerCount: 2,
    });
    expect(links.map((link) => link.provider)).toEqual([
      'Google Flights (outbound)',
      'Google Flights (return)',
      'Kayak',
    ]);
    const outbound = decodeURIComponent(
      links.find((l) => l.id === 'google-flights-outbound')!.url
    );
    const returning = decodeURIComponent(
      links.find((l) => l.id === 'google-flights-return')!.url
    );
    expect(outbound).toContain('one-way flights from BOS to FCO on 2027-10-01');
    expect(returning).toContain('one-way flights from FLR to BOS on 2027-10-07');
    const kayak = links.find((l) => l.id === 'kayak')!.url;
    expect(kayak).toContain('/BOS-FCO/FLR-BOS/2027-10-01/2027-10-07');
    expect(links.some((l) => l.id === 'skyscanner')).toBe(false);
  });

  it('keeps undated open-jaw links working without a broken Kayak multi-city URL', () => {
    const links = buildFlightBookingLinks({
      origin: 'Sydney',
      destination: 'Bangkok',
      departureAirport: 'SYD',
      arrivalAirport: 'BKK',
      airports: ['SYD', 'BKK', 'KBV'],
      primaryMode: 'Flight',
      duration: '9h 30m direct',
      travelDates: 'February',
      travelerCount: 1,
    });
    expect(links.map((link) => link.provider)).toEqual([
      'Google Flights (outbound)',
      'Google Flights (return)',
    ]);
    const outbound = decodeURIComponent(
      links.find((l) => l.id === 'google-flights-outbound')!.url
    );
    const returning = decodeURIComponent(
      links.find((l) => l.id === 'google-flights-return')!.url
    );
    expect(outbound).toContain('one-way flights from SYD to BKK in February');
    expect(returning).toContain('one-way flights from KBV to SYD in February');
    expect(links.some((l) => l.id === 'kayak')).toBe(false);
  });

  it('infers open-jaw from a distinct return city when the third airport code is missing', () => {
    const links = buildFlightBookingLinks({
      origin: 'Sydney',
      destination: 'Bangkok',
      departureAirport: 'SYD',
      arrivalAirport: 'BKK',
      returnCity: 'Krabi',
      airports: ['SYD', 'BKK'],
      primaryMode: 'Flight',
      duration: '9h 30m direct',
      travelDates: 'February',
    });
    expect(links.map((link) => link.provider)).toEqual([
      'Google Flights (outbound)',
      'Google Flights (return)',
    ]);
    const returning = decodeURIComponent(
      links.find((l) => l.id === 'google-flights-return')!.url
    );
    expect(returning).toContain('one-way flights from Krabi to SYD in February');
    expect(links.some((l) => l.id === 'kayak')).toBe(false);
  });

  it('passes the trip traveler count and one-way flag through the plan wrapper', () => {
    const plan = {
      destinationTitle: 'Goa',
      budgetItems: [],
      origin: 'Delhi',
      travelerCount: 3,
      oneWay: true,
      travelStartDate: '2027-03-15',
      travelEndDate: '2027-03-19',
      durationLabel: '5 Days',
      overviewSummary: '',
      flights: {
        ...flight,
        origin: 'Delhi',
        destination: 'Goa',
        departureAirport: 'DEL',
        arrivalAirport: 'GOI',
        rawText: '',
      },
      hotels: [],
      itineraryDays: [],
      weather: { packingList: [] },
      recommendations: [],
      essentials: {
        phrases: [],
        etiquette: [],
        souvenirs: [],
        cash: { notes: [] },
        connectivity: { usefulApps: [] },
        safety: [],
        emergency: [],
      },
    } satisfies ParsedTripPlan;
    const links = buildPlanBookingLinks(plan);
    const sky = links.flights.find((l) => l.id === 'skyscanner')!.url;
    expect(sky).toContain('adultsv2=3');
    expect(sky).toContain('rtn=0');
  });
});

describe('buildHotelBookingLinks', () => {
  it('builds destination-level stay links with structured dates', () => {
    const links = buildHotelBookingLinks({
      destination: 'Tokyo',
      travelDates: 'Dec 20 to 25, 2026',
      travelStartDate: '2026-12-20',
      travelEndDate: '2026-12-25',
    });

    expect(links.map((link) => link.provider)).toEqual(['Booking.com', 'Airbnb', 'Kayak']);
    expect(links[0].url).toContain('booking.com/searchresults.html');
    expect(links[0].url).toContain('checkin=2026-12-20');
    expect(links[0].url).toContain('checkout=2026-12-25');
    expect(links[1].url).toBe('https://www.airbnb.com/s/Tokyo/homes');
    expect(links[2].url).toContain('kayak.com/hotels/Tokyo/2026-12-20/2026-12-25/2adults');
  });

  it('narrows to one hotel on Booking.com and adds a Google Hotels comparison', () => {
    const links = buildHotelBookingLinks({ destination: 'Tokyo', hotelName: 'Park Hyatt Tokyo' });

    expect(links.map((link) => link.provider)).toEqual(['Booking.com', 'Google Hotels']);
    expect(links[0].url).toContain('Park+Hyatt+Tokyo%2C+Tokyo');
    expect(links[1].url).toContain('travel/search?q=Park%20Hyatt%20Tokyo');
  });

  it('derives a checkout date from the trip length', () => {
    const links = buildHotelBookingLinks({
      destination: 'Tokyo',
      travelStartDate: '2026-12-20',
      nights: 6,
    });

    expect(links[0].url).toContain('checkin=2026-12-20');
    expect(links[0].url).toContain('checkout=2026-12-26');
  });
});

describe('buildPlanBookingLinks', () => {
  const plan = {
    destinationTitle: 'Tokyo, Japan',
    budgetItems: [],
    origin: 'Delhi',
    travelDates: 'Dec 20 to 25, 2026',
    travelStartDate: '2026-12-20',
    travelEndDate: '2026-12-25',
    durationLabel: '6 Days',
    overviewSummary: '',
    flights: {
      ...flight,
      rawText: '',
    },
    hotels: [],
    itineraryDays: Array.from({ length: 6 }, (_, index) => ({
      dayNumber: index + 1,
      title: '',
    })),
    weather: { packingList: [] },
    recommendations: [],
    essentials: {
      phrases: [],
      etiquette: [],
      souvenirs: [],
      cash: { notes: [] },
      connectivity: { usefulApps: [] },
      safety: [],
      emergency: [],
    },
  } satisfies ParsedTripPlan;

  it('exposes both flight and stay shortcuts for the header', () => {
    const links = buildPlanBookingLinks(plan);

    expect(links.flights.length).toBeGreaterThan(0);
    expect(links.stays.length).toBeGreaterThan(0);
    expect(nightsFromPlan(plan)).toBe(5);
    const booking = links.stays.find((link) => link.id === 'booking');
    expect(booking?.url).toContain('checkin=2026-12-20');
    expect(booking?.url).toContain('checkout=2026-12-25');
  });

  it('uses the transit destination instead of a multi-city title for flights', () => {
    const multiCityPlan = {
      ...plan,
      destinationTitle: 'Tokyo & Kyoto, Japan',
      flights: {
        ...flight,
        destination: 'Tokyo',
        airports: [],
        departureAirport: undefined,
        arrivalAirport: undefined,
        rawText: '',
      },
    } satisfies ParsedTripPlan;

    const links = buildPlanBookingLinks(multiCityPlan);

    expect(links.flights[0].url).toContain('to%20Tokyo');
    expect(links.flights[0].url).not.toContain('Kyoto');
  });
});

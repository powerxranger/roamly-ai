import { describe, expect, it } from 'vitest';
import { TravelSuccessResponse } from '../types';
import { parseTripResponse } from './parser';

function responseWithPlan(plan: TravelSuccessResponse['plan']): TravelSuccessResponse {
  return {
    success: true,
    thread_id: 'thread-1',
    answer: '',
    plan,
    flight_results: '',
    itinerary: '',
    llm_calls: 1,
  };
}

const basePlan = {
  destination_title: 'Tokyo, Japan',
  duration_label: '3 Days',
  overview_summary: '',
  flights: {},
  hotels: [],
  itinerary_days: [],
  weather: { packing_list: [] },
  recommendations: [],
} satisfies NonNullable<TravelSuccessResponse['plan']>;

describe('parseTripResponse essentials', () => {
  it('maps the destination essentials payload', () => {
    const data = responseWithPlan({
      ...basePlan,
      essentials: {
        country_code: 'JP',
        phrases: [
          {
            local: 'ありがとう',
            english: 'Thank you',
            pronunciation: 'a-ri-ga-to',
            usage: 'Use it after a meal or a favor.',
          },
        ],
        etiquette: ['Do not tip; good service is expected.'],
        souvenirs: [
          { item: 'Tenugui', where_to_buy: 'Asakusa', note: 'Light and packable.' },
        ],
        cash: {
          currency: 'Japanese yen (JPY)',
          daily_range: '¥8,000 - ¥12,000',
          card_acceptance: 'Cards work in most shops, but many temples and small stalls are cash-only.',
          notes: ['Withdraw from 7-Eleven ATMs.'],
        },
        connectivity: {
          sim_and_esim: 'An eSIM works; SIMs are sold at the airport.',
          plugs_and_voltage: 'Type A/B plugs at 100V.',
          transit_card: 'ICOCA card.',
          useful_apps: ['Google Maps', 'Japan Travel'],
        },
        safety: ['Ignore touts near busy nightlife districts.'],
        emergency: [
          { label: 'Police', number: '110', source: 'https://www.npa.go.jp' },
        ],
        emergency_note: 'Confirm locally on arrival.',
        researched_on: '2026-12-13',
      },
    });

    const parsed = parseTripResponse('Tokyo', data);

    expect(parsed.essentials.countryCode).toBe('JP');
    expect(parsed.essentials.phrases[0]).toEqual({
      local: 'ありがとう',
      english: 'Thank you',
      pronunciation: 'a-ri-ga-to',
      usage: 'Use it after a meal or a favor.',
    });
    expect(parsed.essentials.etiquette).toHaveLength(1);
    expect(parsed.essentials.souvenirs[0].whereToBuy).toBe('Asakusa');
    expect(parsed.essentials.cash.dailyRange).toBe('¥8,000 - ¥12,000');
    expect(parsed.essentials.cash.notes).toHaveLength(1);
    expect(parsed.essentials.connectivity.transitCard).toBe('ICOCA card.');
    expect(parsed.essentials.connectivity.usefulApps).toEqual(['Google Maps', 'Japan Travel']);
    expect(parsed.essentials.safety).toEqual(['Ignore touts near busy nightlife districts.']);
    expect(parsed.essentials.emergency[0]).toEqual({
      label: 'Police',
      number: '110',
      source: 'https://www.npa.go.jp',
    });
    expect(parsed.essentials.emergencyNote).toBe('Confirm locally on arrival.');
    expect(parsed.essentials.researchedOn).toBe('2026-12-13');
  });

  it('defaults essentials for legacy plans without the field', () => {
    const parsed = parseTripResponse('Tokyo', responseWithPlan(basePlan));

    expect(parsed.essentials.phrases).toEqual([]);
    expect(parsed.essentials.etiquette).toEqual([]);
    expect(parsed.essentials.souvenirs).toEqual([]);
    expect(parsed.essentials.cash.notes).toEqual([]);
    expect(parsed.essentials.connectivity.usefulApps).toEqual([]);
    expect(parsed.essentials.safety).toEqual([]);
    expect(parsed.essentials.emergency).toEqual([]);
  });
});

describe('parseTripResponse transit and weather metadata', () => {
  it('maps return city and weather provenance', () => {
    const data = responseWithPlan({
      ...basePlan,
      flights: { return_city: 'Osaka' },
      weather: {
        packing_list: ['Light jacket'],
        source: 'openweather',
        timeline: 'Nov 12 to 15',
        temperature: '12C - 18C',
      },
    });
    const parsed = parseTripResponse('Tokyo', data);
    expect(parsed.flights.returnCity).toBe('Osaka');
    expect(parsed.weather.source).toBe('openweather');
    expect(parsed.weather.timeline).toBe('Nov 12 to 15');
    expect(parsed.weather.packingList).toEqual(['Light jacket']);
  });
});

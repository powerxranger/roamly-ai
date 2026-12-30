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

  it('maps structured travel dates and research provenance', () => {
    const data = responseWithPlan({
      ...basePlan,
      travel_dates: 'Dec 20 to 25, 2026',
      travel_start_date: '2026-12-20',
      travel_end_date: '2026-12-25',
      flights: { source: 'live_search' },
      hotels: [
        {
          name: 'Example Hotel',
          tier: 'Boutique',
          description: 'A stay.',
          source: 'model_knowledge',
        },
      ],
    });
    const parsed = parseTripResponse('Tokyo', data);
    expect(parsed.travelDates).toBe('Dec 20 to 25, 2026');
    expect(parsed.travelStartDate).toBe('2026-12-20');
    expect(parsed.travelEndDate).toBe('2026-12-25');
    expect(parsed.flights.source).toBe('live_search');
    expect(parsed.hotels[0].source).toBe('model_knowledge');
  });

  it('omits structured dates for legacy plans', () => {
    const parsed = parseTripResponse('Tokyo', responseWithPlan(basePlan));
    expect(parsed.travelStartDate).toBeUndefined();
    expect(parsed.travelEndDate).toBeUndefined();
  });

  it('maps structured budget fields and stay choice', () => {
    const data = responseWithPlan({
      ...basePlan,
      duration_days: 5,
      currency_code: 'USD',
      estimated_budget: 'Total for 2: $2,800 = flights $1,000 + stays $1,540 + food $200 + buffer $60',
      budget_scope: 'total',
      budget_basis: 'Total for 2',
      stay_choice: 'Boutique Pick',
      budget_items: [
        { category: 'transport', label: 'flights', amount: 1000 },
        { category: 'stays', label: 'stays', amount: 1540 },
        { category: 'food', label: 'food', amount: 200 },
        { category: 'buffer', label: 'buffer', amount: 60 },
      ],
    });
    const parsed = parseTripResponse('Paris', data);
    expect(parsed.durationDays).toBe(5);
    expect(parsed.currencyCode).toBe('USD');
    expect(parsed.budgetScope).toBe('total');
    expect(parsed.budgetBasis).toBe('Total for 2');
    expect(parsed.stayChoice).toBe('Boutique Pick');
    expect(parsed.budgetItems).toHaveLength(4);
    expect(parsed.budgetItems[1]).toEqual({ category: 'stays', label: 'stays', amount: 1540 });
  });

  it('maps budget calculation notes', () => {
    const data = responseWithPlan({
      ...basePlan,
      budget_notes: ['Stays: 2 nights x $100/night = $200'],
    });
    const parsed = parseTripResponse('Paris', data);
    expect(parsed.budgetNotes).toEqual(['Stays: 2 nights x $100/night = $200']);
  });

  it('defaults budget fields for legacy plans', () => {
    const parsed = parseTripResponse('Tokyo', responseWithPlan(basePlan));
    expect(parsed.budgetItems).toEqual([]);
    expect(parsed.budgetNotes).toEqual([]);
    expect(parsed.stayChoice).toBeUndefined();
  });
});

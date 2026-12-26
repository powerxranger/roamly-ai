import { describe, expect, it } from 'vitest';
import { ParsedTripPlan } from '../types';
import { getPlanSectionAvailability, hasTransitContent, hasWeatherContent } from './planSections';

function makePlan(overrides: Partial<ParsedTripPlan> = {}): ParsedTripPlan {
  return {
    destinationTitle: 'Mumbai',
    durationLabel: '2 Days',
    overviewSummary: 'A short trip.',
    flights: { rawText: '' },
    hotels: [],
    itineraryDays: [
      {
        dayNumber: 1,
        title: 'Arrival',
        morning: 'Beach',
        rawText: '',
      },
    ],
    weather: { packingList: [], rawText: '' },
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
    ...overrides,
  };
}

describe('plan section availability', () => {
  it('hides sections whose agent returned nothing', () => {
    const availability = getPlanSectionAvailability(makePlan());

    expect(availability).toEqual({
      overview: true,
      itinerary: true,
      flights: false,
      hotels: false,
      weather: false,
      essentials: false,
    });
  });

  it('shows sections with content', () => {
    const availability = getPlanSectionAvailability(
      makePlan({
        flights: {
          origin: 'Mysore',
          destination: 'Mumbai',
          primaryMode: 'Train',
          rawText: '',
        },
        hotels: [
          {
            name: 'The Resort',
            tier: 'Value',
            description: 'Near the beach.',
          },
        ],
        weather: {
          temperature: '24°C - 27°C',
          packingList: ['Sunscreen'],
          rawText: '',
        },
        essentials: {
          phrases: [
            {
              local: 'नमस्ते',
              english: 'Hello',
            },
          ],
          etiquette: [],
          souvenirs: [],
          cash: { notes: [] },
          connectivity: { usefulApps: [] },
          safety: [],
          emergency: [],
        },
      }),
    );

    expect(availability).toEqual({
      overview: true,
      itinerary: true,
      flights: true,
      hotels: true,
      weather: true,
      essentials: true,
    });
  });

  it('treats origin-only transit as empty', () => {
    expect(hasTransitContent({ origin: 'Mysore', rawText: '' })).toBe(false);
    expect(
      hasTransitContent({
        origin: 'Mysore',
        trainOption: { mode: 'Train', duration: '23h 30m' },
        rawText: '',
      }),
    ).toBe(true);
  });

  it('treats a packing list or raw weather text as weather content', () => {
    expect(hasWeatherContent({ packingList: [], rawText: '' })).toBe(false);
    expect(hasWeatherContent({ packingList: ['Hat'], rawText: '' })).toBe(true);
    expect(hasWeatherContent({ packingList: [], rawText: 'Sunny.' })).toBe(true);
  });

  it('uses raw itinerary text when days are unavailable', () => {
    const availability = getPlanSectionAvailability(
      makePlan({ itineraryDays: [] }),
      { itinerary: 'Day 1: Beach walk' },
    );

    expect(availability.itinerary).toBe(true);
    expect(
      getPlanSectionAvailability(makePlan({ itineraryDays: [] })).itinerary,
    ).toBe(false);
  });
});

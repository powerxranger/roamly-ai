import { describe, expect, it } from 'vitest';
import { formatTransitMode } from './transitMode';

describe('formatTransitMode', () => {
  it('prefers the backend plain-language mode summary when present', () => {
    expect(
      formatTransitMode({
        primaryMode: 'Flight',
        modeSummary: 'Flight to the gateway + 4-5 hr drive',
        airportToDestinationTransit: 'Taxi or shared cab to the hill town.',
      })
    ).toBe('Flight to the gateway + 4-5 hr drive');
  });

  it('ignores a summary that still contains multi-modal jargon', () => {
    expect(
      formatTransitMode({
        primaryMode: 'Multi-modal',
        modeSummary: 'Multi-modal route',
        departureAirport: 'DEL',
        arrivalAirport: 'IXB',
        airportToDestinationTransit: 'Shared taxi to the hill town.',
      })
    ).toBe('Flight + transfer');
  });

  it('uses structured option fields for legacy multi-modal flight plans', () => {
    expect(
      formatTransitMode({
        primaryMode: 'Multi-modal',
        departureAirport: 'DEL',
        arrivalAirport: 'IXB',
        duration: '1h 45m',
        roadOption: {
          mode: 'Road / Drive',
          duration: '4h 30m',
        },
      })
    ).toBe('Flight + road transfer');

    expect(
      formatTransitMode({
        primaryMode: 'Multi-modal',
        departureAirport: 'LHR',
        arrivalAirport: 'CDG',
        trainOption: {
          mode: 'Train',
          duration: '2h 15m',
        },
      })
    ).toBe('Flight + train');

    expect(
      formatTransitMode({
        primaryMode: 'Multi-modal',
        departureAirport: 'DED',
        arrivalAirport: 'HBX',
        trainOption: { mode: 'Train', duration: '2h' },
        roadOption: { mode: 'Road / Drive', duration: '3h' },
      })
    ).toBe('Flight + ground transfer');
  });

  it('treats a flight with a multi-modal route type as flight plus transfer', () => {
    expect(
      formatTransitMode({
        primaryMode: 'Flight',
        routeType: 'Multi-modal Transit',
        departureAirport: 'BLR',
        arrivalAirport: 'IXB',
        airportToDestinationTransit: 'Taxi or shared cab to the hill town.',
      })
    ).toBe('Flight + transfer');
  });

  it('formats simple modes without internal slash notation', () => {
    expect(formatTransitMode({ primaryMode: 'Flight' })).toBe('Flight');
    expect(formatTransitMode({ primaryMode: 'Train' })).toBe('Train');
    expect(formatTransitMode({ primaryMode: 'Road / Drive' })).toBe('Road trip');
    expect(formatTransitMode({ primaryMode: 'Local Transit' })).toBe('Local transit');
  });

  it('falls back to an existing route or duration when mode is missing', () => {
    expect(formatTransitMode({ routeType: 'Short Regional Route' })).toBe(
      'Short Regional Route'
    );
    expect(formatTransitMode({ duration: '3h 30m' })).toBe('3h 30m');
    expect(formatTransitMode({})).toBe('');
  });
});

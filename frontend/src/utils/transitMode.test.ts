import { describe, expect, it } from 'vitest';
import { formatTransitMode } from './transitMode';

describe('formatTransitMode', () => {
  it('prefers the backend plain-language mode summary when present', () => {
    expect(
      formatTransitMode({
        primaryMode: 'Flight',
        modeSummary: 'Flight to Bagdogra + 4-5 hr drive',
        airportToDestinationTransit: 'Taxi or shared cab to Gangtok.',
      })
    ).toBe('Flight to Bagdogra + 4-5 hr drive');
  });

  it('ignores a summary that still contains multi-modal jargon', () => {
    expect(
      formatTransitMode({
        primaryMode: 'Multi-modal',
        modeSummary: 'Multi-modal route',
        departureAirport: 'DEL',
        arrivalAirport: 'IXB',
        airportToDestinationTransit: 'Shared taxi to Gangtok.',
      })
    ).toBe('Flight + road transfer');
  });

  it('turns legacy multi-modal flight plans into concrete wording', () => {
    expect(
      formatTransitMode({
        primaryMode: 'Multi-modal',
        departureAirport: 'DEL',
        arrivalAirport: 'IXB',
        duration: '1h 45m',
        airportToDestinationTransit: 'Shared taxi from Bagdogra to Gangtok (4-5 hours).',
      })
    ).toBe('Flight + road transfer');
  });

  it('names train transfers when the ground leg is rail', () => {
    expect(
      formatTransitMode({
        primaryMode: 'Multi-modal',
        departureAirport: 'LHR',
        arrivalAirport: 'CDG',
        airportToDestinationTransit: 'Take the train from the airport into the city.',
      })
    ).toBe('Flight + train');
  });

  it('stays generic when the transfer mentions both rail and road', () => {
    expect(
      formatTransitMode({
        primaryMode: 'Multi-modal',
        departureAirport: 'DED',
        arrivalAirport: 'HBX',
        airportToDestinationTransit: 'Cab or train from Hubli to Hampi (~3 hours).',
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
        airportToDestinationTransit: 'Taxi or shared cab from Bagdogra to Gangtok (4-5 hours).',
      })
    ).toBe('Flight + road transfer');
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

import { describe, expect, it } from 'vitest';
import { compactFareLabel, transitQuickCard } from './quickCards';

describe('transitQuickCard', () => {
  it('leads with airport codes and shows duration plus carriers', () => {
    const preview = transitQuickCard({
      origin: 'Faridabad',
      destinationTitle: 'Sikkim',
      flights: {
        departureAirport: 'DEL',
        arrivalAirport: 'IXB',
        duration: '1h 45m direct',
        airlines: ['IndiGo', 'Air India', 'Akasa Air', 'SpiceJet'],
        primaryMode: 'Flight',
      },
    });

    expect(preview.title).toBe('DEL → IXB');
    expect(preview.body).toBe('1h 45m direct · IndiGo, Air India, Akasa Air');
  });

  it('falls back to duration when there is no distinct route', () => {
    const preview = transitQuickCard({
      destinationTitle: 'Kyoto',
      flights: {
        duration: '2h 15m',
        primaryMode: 'Train',
        modeRecommendation: 'Take the shinkansen for the fastest city-to-city leg.',
      },
    });

    expect(preview.title).toBe('2h 15m');
    expect(preview.body).toBe('2h 15m');
  });

  it('uses origin and destination names for ground-only trips', () => {
    const preview = transitQuickCard({
      origin: 'Delhi',
      destinationTitle: 'Jaipur',
      flights: {
        primaryMode: 'Road / Drive',
        duration: '5h',
        modeRecommendation: 'Drive via NH 48.',
      },
    });

    expect(preview.title).toBe('Delhi → Jaipur');
    expect(preview.body).toBe('5h');
  });
});

describe('compactFareLabel', () => {
  it('keeps only the first amount for a concise highlight badge', () => {
    expect(
      compactFareLabel(
        'AUD 500 - AUD 1,200 round trip (SYD-BKK) plus AUD 80 - AUD 150 one-way (BKK-HKT)'
      )
    ).toBe('From AUD 500');
    expect(compactFareLabel('\u20b935,000 - \u20b950,000')).toBe('From \u20b935,000');
    expect(compactFareLabel('$450 - $700')).toBe('From $450');
  });

  it('falls back to the original text when no amount is present', () => {
    expect(compactFareLabel('Fares vary by season')).toBe('Fares vary by season');
    expect(compactFareLabel('')).toBe('');
  });
});

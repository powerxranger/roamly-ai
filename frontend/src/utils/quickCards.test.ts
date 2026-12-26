import { describe, expect, it } from 'vitest';
import { transitQuickCard } from './quickCards';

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

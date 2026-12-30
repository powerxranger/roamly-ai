// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

vi.mock('../api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api')>();
  return {
    ...actual,
    getSharedTrip: vi.fn(),
    getDestinationImage: vi.fn().mockResolvedValue(null),
  };
});

import { SharedTripPage } from './SharedTripPage';
import { getSharedTrip } from '../api';

const mockedShared = vi.mocked(getSharedTrip);

const sharedTrip = {
  title: 'Tokyo',
  destination: 'Tokyo',
  origin: 'Delhi',
  query: 'Plan Tokyo',
  answer: 'Here.',
  llm_calls: 1,
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  plan: {
    destination_title: 'Tokyo',
    duration_label: '3 Days',
    overview_summary: 'Temples and food.',
    flights: {},
    hotels: [],
    itinerary_days: [],
    weather: { packing_list: [] },
    recommendations: [],
  },
};

describe('SharedTripPage resilience', () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('distinguishes a transient failure from a missing link and can retry', async () => {
    mockedShared
      .mockRejectedValueOnce(new Error('cold start'))
      .mockResolvedValueOnce(sharedTrip as never);

    render(<SharedTripPage token="share-token" />);

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: /couldn't load this itinerary/i })
      ).toBeTruthy();
    });
    expect(screen.queryByText(/may have been removed/i)).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /try again/i }));

    await waitFor(() => {
      expect(mockedShared).toHaveBeenCalledTimes(2);
      expect(screen.getAllByText(/Tokyo/).length).toBeGreaterThan(0);
    });
    expect(screen.queryByRole('button', { name: /share/i })).toBeNull();
  });

  it('orders tabs to match the overview flow with local essentials last', async () => {
    mockedShared.mockResolvedValueOnce({
      ...sharedTrip,
      plan: {
        ...sharedTrip.plan,
        itinerary_days: [{ day_number: 1, title: 'Day 1', morning: 'Walk' }],
        flights: { primary_mode: 'Flight', duration: '3h direct' },
        hotels: [{ name: 'Hotel', tier: 'Value', description: 'Stay' }],
        weather: { packing_list: ['Layers'], current_conditions: 'Mild' },
        essentials: { phrases: [{ local: 'Hi', english: 'Hello' }] },
      },
    } as never);

    render(<SharedTripPage token="share-token" />);

    await waitFor(() => expect(screen.getByRole('tablist')).toBeTruthy());
    const labels = screen.getAllByRole('tab').map((tab) => tab.textContent?.trim());
    expect(labels).toEqual([
      'Trip Overview',
      'Day-by-Day',
      'Transit & Flights',
      'Stays',
      'Climate & Packing',
      'Local Essentials',
    ]);
  });

  it('shows the unavailable state for a missing link', async () => {
    mockedShared.mockResolvedValueOnce(null);
    render(<SharedTripPage token="missing" />);
    await waitFor(() => {
      expect(
        screen.getByRole('heading', { name: /this itinerary isn't available/i })
      ).toBeTruthy();
    });
  });
});

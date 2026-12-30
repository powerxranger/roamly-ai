// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('./api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./api')>();
  return {
    ...actual,
    checkHealth: vi.fn(),
    ensureGuestToken: vi.fn().mockResolvedValue('guest-token'),
    getTrip: vi.fn(),
    planTravelStream: vi.fn(),
    listShareLinks: vi.fn().mockResolvedValue([]),
    createShareLink: vi.fn(),
    revokeShareLink: vi.fn(),
    revokeAllShareLinks: vi.fn(),
    listTrips: vi.fn().mockResolvedValue([]),
    deleteTrip: vi.fn(),
    getDestinationImage: vi.fn().mockResolvedValue(null),
  };
});

import App from './App';
import { ApiError, checkHealth, getTrip, planTravelStream } from './api';

const mockedHealth = vi.mocked(checkHealth);
const mockedGetTrip = vi.mocked(getTrip);
const mockedPlanStream = vi.mocked(planTravelStream);

const plan = {
  destination_title: 'Tokyo',
  duration_label: '3 Days',
  overview_summary: 'Temples and food.',
  flights: {},
  hotels: [],
  itinerary_days: [],
  weather: { packing_list: [] },
  recommendations: [],
};

const trip = {
  thread_id: 'saved-thread',
  title: 'Tokyo',
  destination: 'Tokyo',
  origin: 'Delhi',
  status: 'completed',
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  plan,
  messages: [
    { role: 'user' as const, content: 'Plan Tokyo', ts: '2026-12-01T00:00:00Z' },
    {
      role: 'assistant' as const,
      content: 'Here is your plan.',
      ts: '2026-12-01T00:00:01Z',
      response_type: 'plan' as const,
      plan,
      llm_calls: 2,
    },
  ],
};

describe('App restore flow', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    Element.prototype.scrollIntoView = vi.fn();
    mockedHealth.mockResolvedValue({
      status: 'ok',
      message: 'ok',
      ready: true,
    } as never);
  });

  afterEach(() => {
    cleanup();
    localStorage.clear();
  });

  it('retries a failed initial restore instead of staying stuck forever', async () => {
    localStorage.setItem('roamly_thread_id', 'saved-thread');
    mockedGetTrip
      .mockRejectedValueOnce(new ApiError('Temporary failure', 502))
      .mockResolvedValue(trip as never);

    render(<App />);

    await waitFor(() => expect(mockedGetTrip).toHaveBeenCalledTimes(2), {
      timeout: 3000,
    });
    await waitFor(() => {
      expect(screen.queryByText(/restoring your trip/i)).toBeNull();
      expect(screen.getAllByText(/Tokyo/).length).toBeGreaterThan(0);
    });
  });

  it('returns to the landing view when the stored trip no longer exists', async () => {
    localStorage.setItem('roamly_thread_id', 'missing-thread');
    mockedGetTrip.mockRejectedValueOnce(new ApiError('Trip not found.', 404));

    render(<App />);

    await waitFor(() => {
      expect(
        screen.getByRole('heading', { level: 1, name: /travel, thoughtfully/i })
      ).toBeTruthy();
      expect(localStorage.getItem('roamly_thread_id')).toBeNull();
    });
  });

  it('clears the stale thread after terminal restore failure and starts fresh', async () => {
    localStorage.setItem('roamly_thread_id', 'stuck-thread');
    mockedGetTrip.mockRejectedValue(new ApiError('Temporary failure', 502));
    mockedPlanStream.mockReturnValue(new Promise(() => {}));

    render(<App />);

    await waitFor(
      () => expect(screen.getByText(/couldn't open that trip/i)).toBeTruthy(),
      { timeout: 5000 }
    );
    expect(localStorage.getItem('roamly_thread_id')).toBeNull();

    fireEvent.change(screen.getByLabelText('Describe your trip'), {
      target: { value: 'Plan a fresh trip to Goa' },
    });
    fireEvent.click(screen.getByRole('button', { name: /plan trip/i }));
    await waitFor(() => expect(mockedPlanStream).toHaveBeenCalled());
    expect(mockedPlanStream.mock.calls[0][0].thread_id).toBeNull();
  });

  it('allows planning when only storage is degraded', async () => {
    mockedHealth.mockResolvedValue({
      status: 'degraded',
      message: 'Storage degraded',
      ready: true,
      missing: [],
    } as never);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByText(/storage is temporarily degraded/i)).toBeTruthy()
    );
    fireEvent.change(screen.getByLabelText('Describe your trip'), {
      target: { value: 'Plan a trip to Goa' },
    });
    expect(
      (screen.getByRole('button', { name: /plan trip/i }) as HTMLButtonElement).disabled
    ).toBe(false);
  });

  it('surfaces missing server configuration instead of spinning forever', async () => {
    mockedHealth.mockResolvedValue({
      status: 'ok',
      message: 'ok',
      ready: false,
      missing: ['DEEPSEEK_API_KEY'],
    } as never);
    render(<App />);
    await waitFor(() =>
      expect(screen.getByText(/missing DEEPSEEK_API_KEY/i)).toBeTruthy()
    );
    fireEvent.change(screen.getByLabelText('Describe your trip'), {
      target: { value: 'Plan a trip to Goa' },
    });
    expect(
      (screen.getByRole('button', { name: /waking server/i }) as HTMLButtonElement).disabled
    ).toBe(true);
  });

  it('scrolls to the start of a newly arrived answer', async () => {
    const scrollSpy = vi.fn();
    Element.prototype.scrollIntoView = scrollSpy;
    mockedPlanStream.mockResolvedValue({
      success: true,
      thread_id: 'answer-thread',
      response_type: 'conversation',
      answer: 'Here is the latest answer.',
      flight_results: '',
      itinerary: '',
      llm_calls: 1,
    } as never);

    render(<App />);
    await waitFor(() => expect(screen.getByLabelText('Describe your trip')).toBeTruthy());
    fireEvent.change(screen.getByLabelText('Describe your trip'), {
      target: { value: 'What should I pack?' },
    });
    fireEvent.click(screen.getByRole('button', { name: /plan trip/i }));

    await waitFor(() => expect(screen.getByText('Here is the latest answer.')).toBeTruthy());
    await waitFor(() => {
      expect(scrollSpy).toHaveBeenCalledWith({ behavior: 'smooth', block: 'start' });
    });
  });

  it('does not submit while an IME composition is active', async () => {
    render(<App />);
    await waitFor(() => expect(mockedHealth).toHaveBeenCalled());
    const input = screen.getByLabelText('Describe your trip');
    fireEvent.change(input, { target: { value: '東京' } });
    fireEvent.keyDown(input, { key: 'Enter', code: 'Enter', keyCode: 229 });
    expect(mockedPlanStream).not.toHaveBeenCalled();
  });
});

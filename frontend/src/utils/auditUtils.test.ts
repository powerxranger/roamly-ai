// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';

import { cleanPlaceLabel, formatDate } from './format';
import { copyToClipboard } from './share';
import { canonicalTransitMode, formatTransitMode } from './transitMode';
import { transitQuickCard } from './quickCards';
import { splitBudgetSummary } from './budget';
import { parseTripResponse } from './parser';
import { renderMarkdownToHtml } from './markdown';

afterEach(() => {
  vi.restoreAllMocks();
});

describe('audit utility regressions', () => {
  it('returns the original string for an unparseable date', () => {
    expect(formatDate('not-a-date')).toBe('not-a-date');
    expect(formatDate('')).toBe('');
  });

  it('does not leak legacy multi-modal jargon for ground-only plans', () => {
    expect(
      formatTransitMode({
        primaryMode: 'Multi-modal',
        roadOption: { mode: 'Road / Drive', duration: '3h' },
      })
    ).toBe('Road trip');
    expect(
      formatTransitMode({
        primaryMode: '',
        routeType: 'Mixed',
        trainOption: { mode: 'Train', duration: '2h' },
      })
    ).toBe('Train');
  });

  it('keeps plain-language summaries that mention mixed transfers', () => {
    expect(
      formatTransitMode({
        primaryMode: 'Flight',
        modeSummary: 'Flight + mixed taxi/bus transfer',
      })
    ).toBe('Flight + mixed taxi/bus transfer');
  });

  it('reports false when the clipboard prompt is cancelled', async () => {
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: vi.fn().mockRejectedValue(new Error('denied')) },
      configurable: true,
    });
    vi.spyOn(window, 'prompt').mockReturnValue(null);

    await expect(copyToClipboard('https://example.com/share/x')).resolves.toBe(false);
  });

  it('normalizes local trip markers and avoids the duplicate route title', () => {
    expect(cleanPlaceLabel('Boston (Local)')).toBe('Boston');
    const card = transitQuickCard({
      origin: 'Boston (Local)',
      destinationTitle: 'Boston',
      flights: {
        origin: 'Boston (Local)',
        destination: 'Boston',
        primaryMode: 'Local Transit',
        modeSummary: 'Local transit',
      },
    });
    expect(card.title).toBe('Local stay');
    expect(JSON.stringify(card)).not.toContain('(Local)');
  });

  it('canonicalizes legacy transit mode spellings', () => {
    expect(canonicalTransitMode('Rail')).toBe('train');
    expect(canonicalTransitMode('Road')).toBe('road');
    expect(canonicalTransitMode('Road / Drive')).toBe('road');
    expect(canonicalTransitMode('Car')).toBe('road');
    expect(canonicalTransitMode('Local Transit')).toBe('local');
    expect(canonicalTransitMode('Multi-modal')).toBe('other');
  });

  it('parses legacy/corrupt plans missing flights or weather without crashing', () => {
    const parsed = parseTripResponse('Jaipur', {
      success: true,
      thread_id: 't',
      answer: 'Plan',
      flight_results: '',
      itinerary: '',
      llm_calls: 1,
      plan: {
        destination_title: 'Jaipur',
        duration_label: '3 Days',
        overview_summary: 'Summary',
        hotels: [],
        itinerary_days: [],
        recommendations: [],
      } as never,
    });
    expect(parsed.destinationTitle).toBe('Jaipur');
    expect(parsed.weather.packingList).toEqual([]);
    expect(parsed.flights.rawText).toBe('');
  });

  it('shows structured budget breakdown when budget text is missing or simple', () => {
    const items = [{ category: 'stays', label: 'stays', amount: 1000 }];
    expect(splitBudgetSummary('', items, 'USD')).toEqual({
      total: '$1,000',
      breakdown: 'Stays $1,000',
      items: [{ category: 'stays', label: 'Stays', amount: '$1,000' }],
    });
    expect(splitBudgetSummary('$1,000 total', items, 'USD').breakdown).toBe(
      'Stays $1,000'
    );
  });

  it('parses one-way plans and keeps the flag through the typed plan', () => {
    const parsed = parseTripResponse('One-way Delhi to Goa', {
      success: true,
      thread_id: 't',
      answer: 'Plan',
      flight_results: '',
      itinerary: '',
      llm_calls: 1,
      plan: {
        destination_title: 'Goa',
        duration_label: '5 Days',
        overview_summary: 'Summary',
        one_way: true,
        traveler_count: 2,
        budget_warning: 'Over cap',
        hotels: [],
        itinerary_days: [],
        recommendations: [],
      } as never,
    });
    expect(parsed.oneWay).toBe(true);
    expect(parsed.travelerCount).toBe(2);
    expect(parsed.budgetWarning).toBe('Over cap');
  });

  it('rejects protocol-relative markdown links', () => {
    expect(renderMarkdownToHtml('[bad](//evil.example/path)')).not.toContain('href="//');
  });

  it('reports true when clipboard write succeeds', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    });

    await expect(copyToClipboard('https://example.com/share/x')).resolves.toBe(true);
    expect(writeText).toHaveBeenCalledWith('https://example.com/share/x');
  });
});

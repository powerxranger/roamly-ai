// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';

import { formatDate } from './format';
import { copyToClipboard } from './share';
import { formatTransitMode } from './transitMode';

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

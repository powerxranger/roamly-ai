import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../api', () => ({
  getDestinationImage: vi.fn(),
}));

import { getDestinationImage } from '../api';
import {
  clearDestinationImageCache,
  loadDestinationImage,
  normalizeImageSubject,
} from './destinationImage';

const mockedLookup = vi.mocked(getDestinationImage);

const tokyoImage = {
  url: 'https://example.com/tokyo.jpg',
  alt: 'Tokyo',
  credit: 'Wikimedia Commons',
  creditUrl: 'https://commons.wikimedia.org/wiki/File:Tokyo.jpg',
};

describe('normalizeImageSubject', () => {
  it('trims, lowercases, and collapses whitespace', () => {
    expect(normalizeImageSubject('  Tokyo,   Japan ')).toBe('tokyo, japan');
  });
});

describe('loadDestinationImage', () => {
  beforeEach(() => {
    clearDestinationImageCache();
    mockedLookup.mockReset();
  });

  it('deduplicates concurrent lookups for the same subject', async () => {
    mockedLookup.mockResolvedValue(tokyoImage);

    const [first, second] = await Promise.all([
      loadDestinationImage('Tokyo'),
      loadDestinationImage(' tokyo '),
    ]);

    expect(first).toEqual(tokyoImage);
    expect(second).toEqual(tokyoImage);
    expect(mockedLookup).toHaveBeenCalledTimes(1);
  });

  it('does not cache a failed lookup, so a later turn can retry', async () => {
    mockedLookup.mockResolvedValueOnce(null).mockResolvedValueOnce(tokyoImage);

    expect(await loadDestinationImage('Tokyo')).toBeNull();
    expect(await loadDestinationImage('Tokyo')).toEqual(tokyoImage);
    expect(mockedLookup).toHaveBeenCalledTimes(2);
  });
});

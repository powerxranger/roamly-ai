// @vitest-environment jsdom
import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../api', () => ({
  getDestinationImage: vi.fn(),
}));

import { getDestinationImage } from '../api';
import { useDestinationImage, useDestinationImageState } from './useDestinationImage';
import { clearDestinationImageCache } from '../utils/destinationImage';

const mockedLookup = vi.mocked(getDestinationImage);
const image = {
  url: 'https://example.com/jaipur.jpg',
  alt: 'Jaipur',
  credit: 'Wikimedia Commons',
  creditUrl: 'https://commons.wikimedia.org/wiki/File:Jaipur.jpg',
};

async function flush() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
}

describe('useDestinationImage', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    clearDestinationImageCache();
    mockedLookup.mockReset();
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it('resolves a destination image', async () => {
    mockedLookup.mockResolvedValue(image);
    const { result } = renderHook(() => useDestinationImage('Jaipur'));

    await flush();

    expect(result.current).toEqual(image);
    expect(mockedLookup).toHaveBeenCalledTimes(1);
  });

  it('retries once after a failed lookup and then stops', async () => {
    mockedLookup.mockResolvedValue(null);
    const { result } = renderHook(() => useDestinationImage('Atlantis'));

    await flush();
    expect(result.current).toBeNull();
    expect(mockedLookup).toHaveBeenCalledTimes(1);

    await act(async () => {
      vi.advanceTimersByTime(1500);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(mockedLookup).toHaveBeenCalledTimes(2);

    await act(async () => {
      vi.advanceTimersByTime(5000);
      await Promise.resolve();
    });
    expect(mockedLookup).toHaveBeenCalledTimes(2);
    expect(result.current).toBeNull();
  });

  it('recovers when the retry succeeds', async () => {
    mockedLookup.mockResolvedValueOnce(null).mockResolvedValueOnce(image);
    const { result } = renderHook(() => useDestinationImage('Jaipur'));

    await flush();
    await act(async () => {
      vi.advanceTimersByTime(1500);
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(result.current).toEqual(image);
  });

  it('clears the retry timer on unmount', async () => {
    mockedLookup.mockResolvedValue(null);
    const { unmount } = renderHook(() => useDestinationImage('Atlantis'));

    await flush();
    unmount();
    await act(async () => {
      vi.advanceTimersByTime(3000);
      await Promise.resolve();
    });

    expect(mockedLookup).toHaveBeenCalledTimes(1);
  });

  it('exposes loading while the lookup is in flight and settles to the image', async () => {
    mockedLookup.mockResolvedValue(image);
    const { result } = renderHook(() => useDestinationImageState('Jaipur'));

    expect(result.current).toEqual({ image: null, loading: true });
    await flush();
    expect(result.current).toEqual({ image, loading: false });
  });

  it('keeps loading through the retry delay and settles empty after failure', async () => {
    mockedLookup.mockResolvedValue(null);
    const { result } = renderHook(() => useDestinationImageState('Atlantis'));

    await flush();
    expect(result.current).toEqual({ image: null, loading: true });

    await act(async () => {
      vi.advanceTimersByTime(1500);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(result.current).toEqual({ image: null, loading: false });
  });

  it('handles an empty subject without fetching', async () => {
    const { result } = renderHook(() => useDestinationImage(undefined));
    await flush();
    expect(result.current).toBeNull();
    expect(mockedLookup).not.toHaveBeenCalled();
  });
});

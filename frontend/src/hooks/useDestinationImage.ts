import { useEffect, useState } from 'react';
import { DestinationImage } from '../types';
import { loadDestinationImage, normalizeImageSubject } from '../utils/destinationImage';

/**
 * Resolve a destination photo without blocking the answer. Text renders
 * immediately; the image fades in when (and if) it is available.
 */
export interface DestinationImageState {
  image: DestinationImage | null;
  loading: boolean;
}

export function useDestinationImageState(subject?: string): DestinationImageState {
  const [state, setState] = useState<DestinationImageState>({
    image: null,
    loading: Boolean(subject && subject.trim()),
  });
  const key = subject ? normalizeImageSubject(subject) : '';

  useEffect(() => {
    if (!key || !subject) {
      setState({ image: null, loading: false });
      return;
    }

    let cancelled = false;
    let retryTimer: number | undefined;
    setState({ image: null, loading: true });

    // One retry covers a transient lookup failure while the traveler is still
    // looking at the plan instead of leaving the hero blank until a reload.
    const load = (attempt: number) => {
      void loadDestinationImage(subject).then((resolved) => {
        if (cancelled) return;
        if (resolved) {
          setState({ image: resolved, loading: false });
          return;
        }
        if (attempt === 0) {
          retryTimer = window.setTimeout(() => load(1), 1500);
          return;
        }
        setState({ image: null, loading: false });
      });
    };

    load(0);

    return () => {
      cancelled = true;
      if (retryTimer !== undefined) {
        window.clearTimeout(retryTimer);
      }
    };
  }, [key, subject]);

  return state;
}

export function useDestinationImage(subject?: string): DestinationImage | null {
  return useDestinationImageState(subject).image;
}

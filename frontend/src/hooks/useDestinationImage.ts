import { useEffect, useState } from 'react';
import { DestinationImage } from '../types';
import { loadDestinationImage, normalizeImageSubject } from '../utils/destinationImage';

/**
 * Resolve a destination photo without blocking the answer. Text renders
 * immediately; the image fades in when (and if) it is available.
 */
export function useDestinationImage(subject?: string): DestinationImage | null {
  const [image, setImage] = useState<DestinationImage | null>(null);
  const key = subject ? normalizeImageSubject(subject) : '';

  useEffect(() => {
    if (!key || !subject) {
      setImage(null);
      return;
    }

    let cancelled = false;
    let retryTimer: number | undefined;
    setImage(null);

    // One retry covers a transient lookup failure while the traveler is still
    // looking at the plan instead of leaving the hero blank until a reload.
    const load = (attempt: number) => {
      void loadDestinationImage(subject).then((resolved) => {
        if (cancelled) return;
        if (resolved) {
          setImage(resolved);
          return;
        }
        if (attempt === 0) {
          retryTimer = window.setTimeout(() => load(1), 1500);
        }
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

  return image;
}

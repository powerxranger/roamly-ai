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
    setImage(null);

    void loadDestinationImage(subject).then((resolved) => {
      if (!cancelled) setImage(resolved);
    });

    return () => {
      cancelled = true;
    };
  }, [key, subject]);

  return image;
}

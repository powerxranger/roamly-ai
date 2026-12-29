import { getDestinationImage } from '../api';
import { DestinationImage } from '../types';

/** Normalise a place name so "City, Country" and " city, country " share a cache entry. */
export function normalizeImageSubject(subject: string): string {
  return subject.trim().toLowerCase().replace(/\s+/g, ' ');
}

/**
 * Shared in-flight/result cache. React StrictMode runs effects twice in
 * development; caching the promise keeps one network lookup per subject.
 */
const imageCache = new Map<string, Promise<DestinationImage | null>>();

export function loadDestinationImage(subject: string): Promise<DestinationImage | null> {
  const key = normalizeImageSubject(subject);
  if (!key) return Promise.resolve(null);

  const cached = imageCache.get(key);
  if (cached) return cached;

  const pending = getDestinationImage(subject).catch(() => null);
  imageCache.set(key, pending);

  // A failed lookup is not permanent: drop it so a later turn can retry.
  void pending.then((image) => {
    if (!image) imageCache.delete(key);
  });

  return pending;
}

/** Exposed for tests and for a future "forget this destination" action. */
export function clearDestinationImageCache(): void {
  imageCache.clear();
}

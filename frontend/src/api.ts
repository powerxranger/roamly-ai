import {
  DestinationImage,
  HealthResponse,
  SharedLinkSummary,
  SharedTrip,
  StreamEvent,
  TravelPlanPayload,
  TravelRequest,
  TravelSuccessResponse,
  TripRecord,
  TripSummary,
} from './types';

// In production on Vercel, VITE_API_BASE_URL points to the Render backend URL (e.g., https://roamly-backend.onrender.com)
// In local dev, an empty string uses Vite's proxy configured in vite.config.ts
const BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '');

export class ApiError extends Error {
  status: number;
  rawError?: string;
  missing?: string[];

  constructor(message: string, status: number, rawError?: string, missing?: string[]) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.rawError = rawError;
    this.missing = missing;
  }
}

/** True when a fetch was cancelled by an AbortController rather than failing. */
export function isAbortError(err: unknown): boolean {
  return (
    (typeof DOMException !== 'undefined' &&
      err instanceof DOMException &&
      err.name === 'AbortError') ||
    (err instanceof Error && err.name === 'AbortError')
  );
}

// Browser-scoped guest profile. The token is a bearer secret: clearing site
// data or switching browsers/devices starts a fresh profile.
const GUEST_TOKEN_KEY = 'roamly_guest_token';
let guestTokenPromise: Promise<string> | null = null;

function readGuestToken(): string | null {
  try {
    return localStorage.getItem(GUEST_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function clearGuestToken(): void {
  try {
    localStorage.removeItem(GUEST_TOKEN_KEY);
  } catch {
    // Storage is best effort (private mode, quota).
  }
}

async function requestGuestToken(): Promise<string> {
  let response: Response;

  try {
    response = await fetch(`${BASE_URL}/api/guest`, { method: 'POST' });
  } catch {
    throw new ApiError('Could not start a guest profile. Please try again.', 0);
  }

  let data: any;
  try {
    data = await response.json();
  } catch {
    // fall through to the status error below
  }

  if (!response.ok || !data?.success || !data?.token) {
    throw new ApiError(
      data?.error || 'Could not start a guest profile. Please try again.',
      response.status
    );
  }

  try {
    localStorage.setItem(GUEST_TOKEN_KEY, data.token);
  } catch {
    // Storage is best effort; the in-memory request still succeeds.
  }

  return data.token as string;
}

export async function ensureGuestToken(): Promise<string> {
  const existing = readGuestToken();
  if (existing) return existing;

  if (!guestTokenPromise) {
    guestTokenPromise = requestGuestToken().finally(() => {
      guestTokenPromise = null;
    });
  }

  return guestTokenPromise;
}

async function authFetch(
  input: string,
  init: RequestInit = {},
  retry = true
): Promise<Response> {
  const token = await ensureGuestToken();
  const headers = new Headers(init.headers || {});
  headers.set('Authorization', `Bearer ${token}`);

  const response = await fetch(input, { ...init, headers });

  // A server reset or cleared profile store invalidates the old token. Mint a
  // fresh guest once and retry the request.
  if (response.status === 401 && retry) {
    clearGuestToken();
    const fresh = await ensureGuestToken();
    const retryHeaders = new Headers(init.headers || {});
    retryHeaders.set('Authorization', `Bearer ${fresh}`);
    return fetch(input, { ...init, headers: retryHeaders });
  }

  return response;
}

export async function checkHealth(timeoutMs = 10000): Promise<HealthResponse> {
  const url = `${BASE_URL}/health`;
  // A cold-started host can leave the request hanging behind its proxy; time
  // it out so the UI can retry and surface the waiting state instead.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(url, {
      signal: controller.signal,
      cache: 'no-store',
    });
    if (!response.ok) {
      throw new ApiError(`Health check failed with HTTP ${response.status}`, response.status);
    }
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Resolve a destination's lead photo. Imagery is best effort: any failure
 * returns null and the card simply renders without a hero.
 */
export async function getDestinationImage(name: string): Promise<DestinationImage | null> {
  const subject = name.trim();
  if (!subject) return null;

  let response: Response;
  try {
    response = await fetch(
      `${BASE_URL}/api/destination-image?name=${encodeURIComponent(subject)}`
    );
  } catch {
    return null;
  }

  let data: any;
  try {
    data = await response.json();
  } catch {
    return null;
  }

  if (!response.ok || !data?.success || typeof data.image !== 'string' || !data.image) {
    return null;
  }

  return {
    url: data.image,
    alt: typeof data.alt === 'string' && data.alt.trim() ? data.alt : subject,
    credit:
      typeof data.credit === 'string' && data.credit.trim()
        ? data.credit
        : 'Wikimedia Commons',
    creditUrl: typeof data.credit_url === 'string' ? data.credit_url : '',
  };
}

export async function planTravel(request: TravelRequest): Promise<TravelSuccessResponse> {
  const url = `${BASE_URL}/api/travel`;

  let response: Response;
  try {
    response = await authFetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(request),
    });
  } catch {
    throw new ApiError(
      'Unable to connect to Roamly. Please check your connection and try again.',
      0
    );
  }

  let data: any;
  try {
    data = await response.json();
  } catch {
    throw new ApiError(
      'Roamly returned an unexpected response. Please try again.',
      response.status
    );
  }

  if (!response.ok || !data.success) {
    const errorMessage = data?.error || 'Something went wrong. Please try again.';
    throw new ApiError(errorMessage, response.status, data?.raw_error, data?.missing);
  }

  return data as TravelSuccessResponse;
}

export async function listTrips(): Promise<TripSummary[]> {
  const response = await authFetch(`${BASE_URL}/api/trips`);

  let data: any;
  try {
    data = await response.json();
  } catch {
    throw new ApiError('Could not load saved trips. Please try again.', response.status);
  }

  if (!response.ok || !data?.success) {
    throw new ApiError(data?.error || 'Could not load saved trips.', response.status);
  }

  return (data.trips || []) as TripSummary[];
}

export async function getTrip(threadId: string): Promise<TripRecord> {
  const response = await authFetch(
    `${BASE_URL}/api/trips/${encodeURIComponent(threadId)}`
  );

  let data: any;
  try {
    data = await response.json();
  } catch {
    throw new ApiError('Could not load trip. Please try again.', response.status);
  }

  if (!response.ok || !data?.success || !data?.trip) {
    throw new ApiError(data?.error || 'Trip not found.', response.status);
  }

  return data.trip as TripRecord;
}

export async function deleteTrip(threadId: string): Promise<void> {
  const response = await authFetch(
    `${BASE_URL}/api/trips/${encodeURIComponent(threadId)}`,
    { method: 'DELETE' }
  );

  if (!response.ok) {
    let data: any;
    try {
      data = await response.json();
    } catch {
      // ignore
    }
    throw new ApiError(data?.error || 'Could not delete trip.', response.status);
  }
}

export async function createShareLink(
  threadId: string,
  plan?: TravelPlanPayload
): Promise<string> {
  const response = await authFetch(
    `${BASE_URL}/api/trips/${encodeURIComponent(threadId)}/share`,
    plan
      ? {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ plan }),
        }
      : { method: 'POST' }
  );

  let data: any;
  try {
    data = await response.json();
  } catch {
    throw new ApiError('Could not share trip. Please try again.', response.status);
  }

  if (!response.ok || !data?.success || !data?.share_token) {
    throw new ApiError(data?.error || 'Could not share this trip.', response.status);
  }

  return data.share_token as string;
}

export async function listShareLinks(threadId: string): Promise<SharedLinkSummary[]> {
  const response = await authFetch(
    `${BASE_URL}/api/trips/${encodeURIComponent(threadId)}/share`
  );

  let data: any;
  try {
    data = await response.json();
  } catch {
    throw new ApiError('Could not load shared links. Please try again.', response.status);
  }

  if (!response.ok || !data?.success) {
    throw new ApiError(data?.error || 'Could not load shared links.', response.status);
  }

  return (data.links || []) as SharedLinkSummary[];
}

export async function revokeShareLink(threadId: string, token: string): Promise<void> {
  const response = await authFetch(
    `${BASE_URL}/api/trips/${encodeURIComponent(threadId)}/share/${encodeURIComponent(token)}`,
    { method: 'DELETE' }
  );

  if (!response.ok) {
    let data: any;
    try {
      data = await response.json();
    } catch {
      // ignore
    }
    throw new ApiError(data?.error || 'Could not revoke this link.', response.status);
  }
}

export async function revokeAllShareLinks(threadId: string): Promise<void> {
  const response = await authFetch(
    `${BASE_URL}/api/trips/${encodeURIComponent(threadId)}/share`,
    { method: 'DELETE' }
  );

  if (!response.ok) {
    let data: any;
    try {
      data = await response.json();
    } catch {
      // ignore
    }
    throw new ApiError(data?.error || 'Could not stop sharing.', response.status);
  }
}

export async function getSharedTrip(token: string): Promise<SharedTrip | null> {
  const response = await fetch(
    `${BASE_URL}/api/share/${encodeURIComponent(token)}`
  );

  if (response.status === 404) {
    return null;
  }

  let data: any;
  try {
    data = await response.json();
  } catch {
    throw new ApiError(
      'Could not load shared itinerary. Please try again.',
      response.status
    );
  }

  if (!response.ok || !data?.success || !data?.trip) {
    throw new ApiError(
      data?.error || 'Could not load this shared itinerary.',
      response.status
    );
  }

  return data.trip as SharedTrip;
}

export async function planTravelStream(
  request: TravelRequest,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal
): Promise<TravelSuccessResponse> {
  const url = `${BASE_URL}/api/travel/stream`;

  let response: Response;
  try {
    response = await authFetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ ...request, stream: true }),
      signal,
    });
  } catch (err: unknown) {
    // A cancelled request is not a connection failure; let the caller handle it.
    if (isAbortError(err)) throw err;

    throw new ApiError(
      'Unable to connect to Roamly. Please check your connection and try again.',
      0
    );
  }

  if (signal?.aborted) {
    throw new DOMException('The request was aborted.', 'AbortError');
  }

  if (!response.ok) {
    let errData: any;
    try {
      errData = await response.json();
    } catch {
      // not json
    }
    const errorMessage = errData?.error || 'Something went wrong. Please try again.';
    throw new ApiError(errorMessage, response.status, errData?.raw_error, errData?.missing);
  }

  if (!response.body) {
    throw new ApiError('Streaming not supported by browser environment.', 0);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let finalResult: TravelSuccessResponse | null = null;

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split('\n\n');
      buffer = blocks.pop() || '';

      for (const block of blocks) {
        const trimmed = block.trim();
        if (!trimmed.startsWith('data:')) continue;
        const jsonStr = trimmed.slice(5).trim();
        if (!jsonStr) continue;

        try {
          const parsed: StreamEvent = JSON.parse(jsonStr);
          onEvent(parsed);

          if (parsed.event === 'complete' && parsed.result) {
            finalResult = parsed.result;
          } else if (parsed.event === 'error') {
            throw new ApiError(
              parsed.error || 'Something went wrong while preparing your plan. Please try again.',
              parsed.status_code || 500,
              undefined,
              parsed.missing
            );
          }
        } catch (e) {
          if (e instanceof ApiError) throw e;
          console.error('[SSE] Failed to parse stream event JSON:', jsonStr, e);
        }
      }
    }
  } finally {
    reader.releaseLock();
  }

  if (!finalResult) {
    throw new ApiError('The connection ended before your plan was ready. Please try again.', 500);
  }

  return finalResult;
}

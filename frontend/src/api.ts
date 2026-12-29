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
  retryAfter?: number;

  constructor(
    message: string,
    status: number,
    rawError?: string,
    missing?: string[],
    retryAfter?: number
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.rawError = rawError;
    this.missing = missing;
    this.retryAfter = retryAfter;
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

async function readJson(response: Response): Promise<{ data: any; parsed: boolean }> {
  try {
    return { data: await response.json(), parsed: true };
  } catch {
    return { data: undefined, parsed: false };
  }
}

function apiErrorFrom(data: any, fallback: string, status: number): ApiError {
  const retryAfter =
    typeof data?.retry_after === 'number' ? data.retry_after : undefined;
  return new ApiError(
    data?.error || fallback,
    status,
    data?.raw_error,
    data?.missing,
    retryAfter
  );
}

async function assertSuccessResponse(
  response: Response,
  fallback: string,
  predicate: (data: any) => boolean = (data) => Boolean(data?.success)
): Promise<any> {
  const { data, parsed } = await readJson(response);
  if (!response.ok || !parsed || data == null || !predicate(data)) {
    throw apiErrorFrom(data, fallback, response.status);
  }
  return data;
}

async function assertOkResponse(response: Response, fallback: string): Promise<void> {
  if (response.ok) return;
  const { data } = await readJson(response);
  throw apiErrorFrom(data, fallback, response.status);
}

// Browser-scoped guest profile. The token is a bearer secret: clearing site
// data or switching browsers/devices starts a fresh profile.
const GUEST_TOKEN_KEY = 'roamly_guest_token';
let guestToken: string | null = null;
let guestTokenPromise: Promise<string> | null = null;

function readStoredGuestToken(): string | null {
  try {
    return localStorage.getItem(GUEST_TOKEN_KEY);
  } catch {
    return null;
  }
}

function currentGuestToken(): string | null {
  const stored = readStoredGuestToken();
  if (stored && stored !== guestToken) {
    // Another tab may have refreshed the profile; adopt the shared token.
    guestToken = stored;
  }
  return guestToken;
}

export function clearGuestToken(): void {
  guestToken = null;
  try {
    localStorage.removeItem(GUEST_TOKEN_KEY);
  } catch {
    // Storage is best effort (private mode, quota).
  }
}

const DEFAULT_REQUEST_TIMEOUT_MS = 20000;

async function fetchWithTimeout(
  input: string,
  init: RequestInit = {},
  timeoutMs = DEFAULT_REQUEST_TIMEOUT_MS
): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const external = init.signal;
  const onAbort = () => controller.abort();
  if (external) {
    if (external.aborted) controller.abort();
    else external.addEventListener('abort', onAbort, { once: true });
  }
  try {
    return await fetch(input, { ...init, signal: controller.signal });
  } finally {
    clearTimeout(timer);
    external?.removeEventListener('abort', onAbort);
  }
}

async function requestGuestToken(): Promise<string> {
  let response: Response;

  try {
    response = await fetchWithTimeout(`${BASE_URL}/api/guest`, { method: 'POST' });
  } catch {
    throw new ApiError('Could not start a guest profile. Please try again.', 0);
  }

  const data = await assertSuccessResponse(
    response,
    'Could not start a guest profile. Please try again.',
    (payload) => Boolean(payload?.success && payload?.token)
  );

  guestToken = data.token as string;

  try {
    localStorage.setItem(GUEST_TOKEN_KEY, guestToken);
  } catch {
    // Storage is best effort; the in-memory token still keeps this profile
    // stable for the rest of the session.
  }

  return guestToken;
}

export async function ensureGuestToken(): Promise<string> {
  const existing = currentGuestToken();
  if (existing) return existing;

  if (!guestTokenPromise) {
    guestTokenPromise = requestGuestToken().finally(() => {
      guestTokenPromise = null;
    });
  }

  return guestTokenPromise;
}

async function refreshGuestToken(failedToken: string): Promise<string> {
  const current = currentGuestToken();
  if (current && current !== failedToken) return current;
  if (guestTokenPromise) return guestTokenPromise;

  clearGuestToken();
  guestTokenPromise = requestGuestToken().finally(() => {
    guestTokenPromise = null;
  });
  return guestTokenPromise;
}

async function authFetch(
  input: string,
  init: RequestInit = {},
  retry = true,
  timeoutMs: number | null = DEFAULT_REQUEST_TIMEOUT_MS
): Promise<Response> {
  const token = await ensureGuestToken();
  const headers = new Headers(init.headers || {});
  headers.set('Authorization', `Bearer ${token}`);

  const send = async (requestHeaders: Headers): Promise<Response> => {
    try {
      if (timeoutMs == null) return await fetch(input, { ...init, headers: requestHeaders });
      return await fetchWithTimeout(input, { ...init, headers: requestHeaders }, timeoutMs);
    } catch (err) {
      if (
        timeoutMs != null &&
        isAbortError(err) &&
        !init.signal?.aborted
      ) {
        throw new ApiError('The request timed out. Please try again.', 0);
      }
      throw err;
    }
  };

  const response = await send(headers);

  // A server reset or cleared profile store invalidates the old token. Mint a
  // fresh guest once and retry the request. Concurrent 401s share one refresh
  // so every caller stays on the same guest profile.
  if (response.status === 401 && retry) {
    const fresh = await refreshGuestToken(token);
    const retryHeaders = new Headers(init.headers || {});
    retryHeaders.set('Authorization', `Bearer ${fresh}`);
    return send(retryHeaders);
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
    const { data, parsed } = await readJson(response);
    if (!parsed || data == null || typeof data.status !== 'string') {
      if (!response.ok) {
        throw new ApiError(
          `Health check failed with HTTP ${response.status}`,
          response.status
        );
      }
      throw new ApiError('Health check failed with an invalid response.', response.status);
    }
    // A 503 degraded response still carries actionable health details
    // (ready/status/missing); let the UI distinguish degradation from downtime.
    if (!response.ok && typeof data.ready !== 'boolean') {
      throw new ApiError(`Health check failed with HTTP ${response.status}`, response.status);
    }
    return data as HealthResponse;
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

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 10000);
  try {
    let response: Response;
    try {
      response = await fetch(
        `${BASE_URL}/api/destination-image?name=${encodeURIComponent(subject)}`,
        { signal: controller.signal }
      );
    } catch {
      return null;
    }

    const { data, parsed } = await readJson(response);
    if (!response.ok || !parsed || !data?.success || typeof data.image !== 'string' || !data.image) {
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
  } finally {
    clearTimeout(timer);
  }
}

export async function listTrips(): Promise<TripSummary[]> {
  const response = await authFetch(`${BASE_URL}/api/trips`);
  const data = await assertSuccessResponse(
    response,
    'Could not load saved trips. Please try again.'
  );
  return (data.trips || []) as TripSummary[];
}

export async function getTrip(threadId: string): Promise<TripRecord> {
  const response = await authFetch(
    `${BASE_URL}/api/trips/${encodeURIComponent(threadId)}`
  );
  const data = await assertSuccessResponse(
    response,
    'Could not load trip. Please try again.',
    (payload) => Boolean(payload?.success && payload?.trip)
  );
  return data.trip as TripRecord;
}

export async function deleteTrip(threadId: string): Promise<void> {
  const response = await authFetch(
    `${BASE_URL}/api/trips/${encodeURIComponent(threadId)}`,
    { method: 'DELETE' }
  );
  await assertOkResponse(response, 'Could not delete trip.');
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
  const data = await assertSuccessResponse(
    response,
    'Could not share trip. Please try again.',
    (payload) => Boolean(payload?.success && payload?.share_token)
  );
  return data.share_token as string;
}

export async function listShareLinks(threadId: string): Promise<SharedLinkSummary[]> {
  const response = await authFetch(
    `${BASE_URL}/api/trips/${encodeURIComponent(threadId)}/share`
  );
  const data = await assertSuccessResponse(
    response,
    'Could not load shared links. Please try again.'
  );
  return (data.links || []) as SharedLinkSummary[];
}

export async function revokeShareLink(threadId: string, token: string): Promise<void> {
  const response = await authFetch(
    `${BASE_URL}/api/trips/${encodeURIComponent(threadId)}/share/${encodeURIComponent(token)}`,
    { method: 'DELETE' }
  );
  await assertOkResponse(response, 'Could not revoke this link.');
}

export async function revokeAllShareLinks(threadId: string): Promise<void> {
  const response = await authFetch(
    `${BASE_URL}/api/trips/${encodeURIComponent(threadId)}/share`,
    { method: 'DELETE' }
  );
  await assertOkResponse(response, 'Could not stop sharing.');
}

export async function getSharedTrip(
  token: string,
  timeoutMs = 20000
): Promise<SharedTrip | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    let response: Response;
    try {
      response = await fetch(
        `${BASE_URL}/api/share/${encodeURIComponent(token)}`,
        { signal: controller.signal }
      );
    } catch {
      throw new ApiError(
        'Could not load shared itinerary. Please try again.',
        0
      );
    }

    if (response.status === 404) {
      return null;
    }

    const data = await assertSuccessResponse(
      response,
      'Could not load shared itinerary. Please try again.',
      (payload) => Boolean(payload?.success && payload?.trip)
    );
    return data.trip as SharedTrip;
  } finally {
    clearTimeout(timer);
  }
}

export async function planTravelStream(
  request: TravelRequest,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal
): Promise<TravelSuccessResponse> {
  const url = `${BASE_URL}/api/travel/stream`;

  let response: Response;
  try {
    response = await authFetch(
      url,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ ...request, stream: true }),
        signal,
      },
      true,
      null
    );
  } catch (err: unknown) {
    // A cancelled request is not a connection failure; preserve API errors
    // (guest creation rate limits, storage outages) instead of masking them.
    if (isAbortError(err) || err instanceof ApiError) throw err;

    throw new ApiError(
      'Unable to connect to Roamly. Please check your connection and try again.',
      0
    );
  }

  if (signal?.aborted) {
    throw new DOMException('The request was aborted.', 'AbortError');
  }

  if (!response.ok) {
    const { data } = await readJson(response);
    throw apiErrorFrom(
      data,
      'Something went wrong. Please try again.',
      response.status
    );
  }

  if (!response.body) {
    throw new ApiError('Streaming not supported by browser environment.', 0);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let finalResult: TravelSuccessResponse | null = null;

  const processBlock = (block: string) => {
    const dataLines = block
      .split(/\r?\n/)
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trimStart());
    if (dataLines.length === 0) return; // comment/keep-alive block
    const jsonStr = dataLines.join('\n').trim();
    if (!jsonStr) return;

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
          parsed.missing,
          parsed.retry_after
        );
      }
    } catch (e) {
      if (e instanceof ApiError) throw e;
      console.error('[SSE] Failed to parse stream event JSON:', jsonStr, e);
    }
  };

  const processBuffer = (flush = false) => {
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() || '';
    for (const block of blocks) processBlock(block);
    if (flush && buffer.trim()) {
      processBlock(buffer);
      buffer = '';
    }
  };

  let streamCompleted = false;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      processBuffer();
    }
    buffer += decoder.decode();
    processBuffer(true);
    streamCompleted = true;
  } finally {
    if (!streamCompleted) {
      try {
        await reader.cancel();
      } catch {
        // Stream already closed or aborted.
      }
    }
    reader.releaseLock();
  }

  if (!finalResult) {
    throw new ApiError('The connection ended before your plan was ready. Please try again.', 500);
  }

  return finalResult;
}

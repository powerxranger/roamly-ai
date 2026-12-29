import { beforeEach, describe, expect, it, vi } from 'vitest';

type ApiModule = typeof import('./api');
let api: ApiModule;

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function installStorage(initial: Record<string, string> = {}, failWrites = false) {
  const store = new Map(Object.entries(initial));
  const storage = {
    getItem: vi.fn((key: string) => (store.has(key) ? store.get(key)! : null)),
    setItem: vi.fn((key: string, value: string) => {
      if (failWrites) throw new Error('storage blocked');
      store.set(key, value);
    }),
    removeItem: vi.fn((key: string) => {
      store.delete(key);
    }),
  };
  vi.stubGlobal('localStorage', storage);
  return storage;
}

function authOf(init?: RequestInit): string | null {
  if (!init?.headers) return null;
  if (init.headers instanceof Headers) return init.headers.get('Authorization');
  return (init.headers as Record<string, string>).Authorization ?? null;
}

describe('api client', () => {
  beforeEach(async () => {
    vi.resetModules();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    api = await import('./api');
  });

  it('keeps the guest token in memory when localStorage writes are blocked', async () => {
    vi.stubGlobal('localStorage', {
      getItem: vi.fn(() => null),
      setItem: vi.fn(() => {
        throw new Error('quota exceeded');
      }),
      removeItem: vi.fn(),
    });
    const fetchMock = vi
      .fn()
      .mockResolvedValue(jsonResponse({ success: true, token: 'guest-token' }));
    vi.stubGlobal('fetch', fetchMock);

    const first = await api.ensureGuestToken();
    const second = await api.ensureGuestToken();

    expect(first).toBe('guest-token');
    expect(second).toBe('guest-token');
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('refreshes once for concurrent 401 responses and keeps one guest profile', async () => {
    installStorage({ roamly_guest_token: 'old-token' });
    let guestCreates = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/api/guest')) {
        guestCreates += 1;
        await new Promise((resolve) => setTimeout(resolve, 5));
        return jsonResponse({ success: true, token: 'new-token' });
      }
      if (url.endsWith('/api/trips')) {
        const auth = authOf(init);
        if (auth === 'Bearer old-token') {
          return jsonResponse({ success: false, error: 'Invalid guest token' }, 401);
        }
        if (auth === 'Bearer new-token') {
          return jsonResponse({ success: true, trips: [] });
        }
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    const [first, second] = await Promise.all([api.listTrips(), api.listTrips()]);

    expect(first).toEqual([]);
    expect(second).toEqual([]);
    expect(guestCreates).toBe(1);
    const retriedAuth = fetchMock.mock.calls
      .filter(([input]) => String(input).endsWith('/api/trips'))
      .map(([, init]) => authOf(init));
    expect(retriedAuth.filter((auth) => auth === 'Bearer new-token')).toHaveLength(2);
  });

  it('preserves guest-creation ApiErrors in planTravelStream', async () => {
    installStorage();
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse(
          { success: false, error: 'Too many profiles', retry_after: 60 },
          429
        )
      )
    );

    await expect(
      api.planTravelStream({ message: 'Plan Kyoto' }, vi.fn())
    ).rejects.toMatchObject({
      name: 'ApiError',
      status: 429,
      message: 'Too many profiles',
      retryAfter: 60,
    });
  });

  it('parses split SSE chunks, comments, and a final result', async () => {
    installStorage({ roamly_guest_token: 'guest-token' });
    const encoder = new TextEncoder();
    const chunks = [
      ': keep-alive\n\n',
      'data: {"event":"start","thread_id":"t1"}\r\n\r\n',
      'data: {"event":"node_complete","node":"router"}\n\n' +
        'data: {"event":"complete","result":{"success":true,"thread_id":"t1","answer":"ok","flight_results":"","itinerary":"","llm_calls":1}}',
    ];
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
        controller.close();
      },
    });
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(new Response(body, { status: 200 }))
    );
    const events: string[] = [];

    const result = await api.planTravelStream({ message: 'Plan Kyoto' }, (event) => {
      events.push(event.event);
    });

    expect(events).toEqual(['start', 'node_complete', 'complete']);
    expect(result.thread_id).toBe('t1');
  });

  it('raises SSE error events with status and retry_after', async () => {
    installStorage({ roamly_guest_token: 'guest-token' });
    const encoder = new TextEncoder();
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          encoder.encode(
            'data: {"event":"error","status_code":429,"error":"Slow down","retry_after":30}\n\n'
          )
        );
        controller.close();
      },
    });
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(new Response(body, { status: 200 }))
    );

    await expect(
      api.planTravelStream({ message: 'Plan Kyoto' }, vi.fn())
    ).rejects.toMatchObject({
      status: 429,
      message: 'Slow down',
      retryAfter: 30,
    });
  });

  it('adopts a newer guest token written by another tab', async () => {
    const storage = installStorage({ roamly_guest_token: 'tab-a-token' });
    const seenAuth: Array<string | null> = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
        seenAuth.push(authOf(init));
        return jsonResponse({ success: true, trips: [] });
      })
    );

    await api.listTrips();
    // Another tab refreshes the profile in shared storage.
    storage.setItem('roamly_guest_token', 'tab-b-token');
    await api.listTrips();

    expect(seenAuth).toEqual(['Bearer tab-a-token', 'Bearer tab-b-token']);
  });

  it('parses degraded 503 health responses instead of treating them as offline', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse(
          {
            status: 'degraded',
            message: 'Storage degraded',
            ready: true,
            missing: [],
          },
          503
        )
      )
    );

    await expect(api.checkHealth()).resolves.toMatchObject({
      status: 'degraded',
      ready: true,
    });
  });

  it('returns null when destination imagery is unavailable', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')));
    await expect(api.getDestinationImage('Jaipur')).resolves.toBeNull();

    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(jsonResponse({ success: true, image: null }))
    );
    await expect(api.getDestinationImage('Jaipur')).resolves.toBeNull();
  });

  it('distinguishes a missing shared itinerary from other failures', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(jsonResponse({ success: false, error: 'gone' }, 404))
    );
    await expect(api.getSharedTrip('missing-token')).resolves.toBeNull();

    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(jsonResponse({ success: false, error: 'boom' }, 500))
    );
    await expect(api.getSharedTrip('some-token')).rejects.toMatchObject({
      status: 500,
      message: 'boom',
    });
  });
});

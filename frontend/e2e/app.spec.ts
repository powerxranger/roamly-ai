import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

const HERO_IMAGE =
  'data:image/svg+xml;utf8,' +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="400"><rect width="800" height="400" fill="#E9A23B"/><text x="40" y="200" font-size="48">Jaipur</text></svg>'
  );

const PLAN = {
  destination_title: 'Jaipur',
  origin: 'Delhi',
  duration_label: '3 Days',
  currency_code: 'INR',
  estimated_budget: '₹12,000',
  overview_summary: 'Forts, bazaars, and local food.',
  flights: {},
  hotels: [],
  itinerary_days: [],
  weather: { packing_list: [] },
  recommendations: [],
  followup_suggestions: [],
};

const RESULT = {
  success: true,
  thread_id: 'thread-e2e',
  response_type: 'plan',
  query: 'Plan a 3-day trip to Jaipur from Delhi',
  answer: 'Here is your Jaipur plan.',
  plan: PLAN,
  destination: 'Jaipur',
  flight_results: '',
  itinerary: '',
  followup_suggestions: [],
  image_query: null,
  image_kind: 'none',
  llm_calls: 1,
};

async function mockApi(page: Page, options: { imageFailures?: number } = {}) {
  const state = {
    imageCalls: 0,
    sharedLinks: [] as { token: string; destination: string }[],
    savedTrip: null as unknown,
  };
  const imageFailures = options.imageFailures ?? 0;

  await page.route('**/health', (route) =>
    route.fulfill({
      json: { status: 'ok', message: 'ok', ready: true },
    })
  );

  await page.route('**/api/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();

    if (path === '/api/guest' && method === 'POST') {
      return route.fulfill({
        json: { success: true, token: 'e2e-token', user_id: 'usr_e2e' },
      });
    }

    if (path === '/api/travel/stream' && method === 'POST') {
      state.savedTrip = {
        thread_id: 'thread-e2e',
        title: 'Jaipur',
        destination: 'Jaipur',
        origin: 'Delhi',
        status: 'completed',
        created_at: '2026-12-01T00:00:00Z',
        updated_at: '2026-12-01T00:00:00Z',
        plan: PLAN,
        messages: [
          { role: 'user', content: RESULT.query, ts: '2026-12-01T00:00:00Z' },
          {
            role: 'assistant',
            content: RESULT.answer,
            response_type: 'plan',
            plan: PLAN,
            llm_calls: 1,
            ts: '2026-12-01T00:00:01Z',
          },
        ],
      };
      const events = [
        { event: 'start', thread_id: 'thread-e2e' },
        {
          event: 'node_complete',
          node: 'router',
          intent_type: 'new_trip',
          needs_flights: true,
          needs_hotels: true,
          needs_weather: true,
          needs_itinerary: true,
          needs_essentials: true,
        },
        { event: 'complete', result: RESULT },
      ];
      return route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        body: events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join(''),
      });
    }

    if (path === '/api/destination-image') {
      state.imageCalls += 1;
      if (state.imageCalls <= imageFailures) {
        return route.fulfill({ json: { success: true, image: null } });
      }
      return route.fulfill({
        json: {
          success: true,
          image: HERO_IMAGE,
          alt: 'Jaipur',
          credit: 'Test Photo',
          credit_url: 'https://example.com/photo',
        },
      });
    }

    if (path === '/api/trips' && method === 'GET') {
      return route.fulfill({ json: { success: true, trips: [] } });
    }

    if (path === '/api/trips/thread-e2e' && method === 'GET') {
      if (!state.savedTrip) {
        return route.fulfill({
          status: 404,
          json: { success: false, error: 'Trip not found.' },
        });
      }
      return route.fulfill({ json: { success: true, trip: state.savedTrip } });
    }

    if (path === '/api/trips/thread-e2e/share') {
      if (method === 'GET') {
        return route.fulfill({ json: { success: true, links: state.sharedLinks } });
      }
      if (method === 'POST') {
        const token = 'share-token-e2e';
        if (!state.sharedLinks.some((link) => link.token === token)) {
          state.sharedLinks.push({ token, destination: 'Jaipur' });
        }
        return route.fulfill({ json: { success: true, share_token: token } });
      }
      if (method === 'DELETE') {
        state.sharedLinks = [];
        return route.fulfill({ json: { success: true } });
      }
    }

    if (path === '/api/trips/thread-e2e/share/share-token-e2e' && method === 'DELETE') {
      state.sharedLinks = state.sharedLinks.filter((link) => link.token !== 'share-token-e2e');
      return route.fulfill({ json: { success: true } });
    }

    if (path === '/api/share/share-token-e2e') {
      return route.fulfill({
        json: { success: true, trip: state.savedTrip },
      });
    }

    return route.fulfill({
      status: 404,
      json: { success: false, error: `Unmocked ${method} ${path}` },
    });
  });

  return state;
}

async function stubClipboard(page: Page) {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: async (text: string) => {
          (window as unknown as { __copied?: string }).__copied = text;
        },
      },
    });
  });
}

async function submitPrompt(page: Page) {
  await page.getByLabel('Describe your trip').fill('Plan a 3-day trip to Jaipur from Delhi');
  await page.getByRole('button', { name: /plan trip/i }).click();
}

test('plans a trip, restores it after reload, shares it, and opens the read-only link', async ({
  page,
}) => {
  await stubClipboard(page);
  const state = await mockApi(page);

  await page.goto('/');
  await expect(
    page.getByRole('heading', { level: 1, name: /travel, thoughtfully/i })
  ).toBeVisible();
  await submitPrompt(page);

  await expect(page.getByRole('heading', { name: 'Jaipur' })).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.locator('img[alt="Jaipur"]').first()).toBeVisible();

  await page.getByRole('button', { name: /^share$/i }).click();
  await expect(page.getByRole('button', { name: /link copied/i })).toBeVisible();
  const copied = await page.evaluate(
    () => (window as unknown as { __copied?: string }).__copied
  );
  expect(copied).toContain('/share/share-token-e2e');
  expect(state.sharedLinks).toHaveLength(1);

  await page.reload();
  await expect(page.getByRole('heading', { name: 'Jaipur' })).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.locator('img[alt="Jaipur"]').first()).toBeVisible();

  await page.goto('/share/share-token-e2e');
  await expect(page.getByRole('heading', { name: 'Jaipur' })).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByText(/shared itinerary/i)).toBeVisible();
  await expect(page.getByRole('button', { name: /^share$/i })).toHaveCount(0);
});

test('retries a transient hero-image failure while the plan stays readable', async ({
  page,
}) => {
  const state = await mockApi(page, { imageFailures: 1 });

  await page.goto('/');
  await submitPrompt(page);

  await expect(page.getByRole('heading', { name: 'Jaipur' })).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.locator('img[alt="Jaipur"]').first()).toBeVisible({
    timeout: 10_000,
  });
  expect(state.imageCalls).toBeGreaterThanOrEqual(2);
});

test('landing and plan views have no axe-detectable WCAG A/AA violations', async ({
  page,
}) => {
  await mockApi(page);
  await page.goto('/');
  await expect(
    page.getByRole('heading', { level: 1, name: /travel, thoughtfully/i })
  ).toBeVisible();
  await expect(
    page.getByRole('button', { name: /open postcard/i }).first()
  ).toBeEnabled();

  const landing = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa'])
    .analyze();
  expect(landing.violations).toEqual([]);

  await submitPrompt(page);
  await expect(page.getByRole('heading', { name: 'Jaipur' })).toBeVisible({
    timeout: 10_000,
  });
  const plan = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa'])
    .analyze();
  expect(plan.violations).toEqual([]);
});

test('recovers once from a stale guest token on 401', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('roamly_guest_token', 'old-token');
  });
  const state = await mockApi(page);
  let guestMints = 0;
  await page.route('**/api/guest', (route) => {
    guestMints += 1;
    return route.fulfill({ json: { success: true, token: 'fresh-token' } });
  });
  await page.route('**/api/trips', (route) => {
    const auth = route.request().headers()['authorization'];
    if (auth === 'Bearer old-token') {
      return route.fulfill({
        status: 401,
        json: { success: false, error: 'Invalid guest token.' },
      });
    }
    if (auth !== 'Bearer fresh-token') {
      return route.fulfill({ status: 401, json: { success: false, error: 'bad auth' } });
    }
    return route.fulfill({ json: { success: true, trips: [] } });
  });

  await page.goto('/');
  await expect(page.getByRole('button', { name: 'My Trips' })).toBeVisible();
  await page.getByRole('button', { name: 'My Trips' }).click();
  await expect(page.getByText('No saved trips yet')).toBeVisible({
    timeout: 10_000,
  });
  expect(guestMints).toBe(1);
  expect(state.savedTrip).toBeNull();
});

test('shows a clear error and retry action when planning is rate limited', async ({
  page,
}) => {
  await mockApi(page);
  await page.route('**/api/travel/stream', (route) =>
    route.fulfill({
      status: 429,
      json: {
        success: false,
        error: 'AI rate limit temporarily reached. Please wait 10-15 seconds and try again.',
        retry_after: 15,
      },
    })
  );

  await page.goto('/');
  await submitPrompt(page);
  await expect(page.getByRole('alert').filter({ hasText: /rate limit/i })).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByRole('button', { name: /retry request/i })).toBeVisible();
});

test('malformed share URLs render the unavailable state without crashing', async ({
  page,
}) => {
  await mockApi(page);
  // Vite's dev middleware rejects malformed URIs before serving index.html;
  // emulate the production SPA rewrite so the client-side decode path runs.
  await page.route('**/share/%E0%A4%A', async (route) => {
    const index = await page.request.get('http://127.0.0.1:4173/');
    await route.fulfill({ response: index });
  });
  await page.goto('/share/%E0%A4%A');
  await expect(
    page.getByRole('heading', { name: /this itinerary isn't available/i })
  ).toBeVisible();
});

import React, { useEffect, useState } from 'react';
import { Compass } from 'lucide-react';
import { getSharedTrip } from '../api';
import { SharedTrip, TravelSuccessResponse } from '../types';
import { parseTripResponse } from '../utils/parser';
import { useDestinationImageState } from '../hooks/useDestinationImage';
import { ResultsViewer } from './ResultsViewer';
import { PrintablePlan } from './PrintablePlan';

interface SharedTripPageProps {
  token: string;
}

const SharedHeader: React.FC = () => (
  <header className="border-b border-line bg-paper print:hidden">
    <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-4 sm:px-6 lg:px-8">
      <a href="/" className="flex items-center gap-2.5">
        <span className="flex h-9 w-9 items-center justify-center rounded-full border border-terracotta/30 bg-terracotta/10 text-terracotta">
          <Compass aria-hidden="true" className="h-4 w-4" />
        </span>
        <span className="font-display text-xl font-semibold tracking-tight text-ink">Roamly</span>
      </a>

      <div className="flex items-center gap-3">
        <span className="hidden font-mono text-[10px] uppercase tracking-[0.16em] text-muted sm:inline">
          Shared itinerary
        </span>
        <a
          href="/"
          className="rounded-full border border-terracotta bg-terracotta px-4 py-2 text-xs font-semibold text-cream transition hover:bg-[#8F371A]"
        >
          Plan your own
        </a>
      </div>
    </div>
  </header>
);

export const SharedTripPage: React.FC<SharedTripPageProps> = ({ token }) => {
  const [trip, setTrip] = useState<SharedTrip | null>(null);
  const [state, setState] = useState<'loading' | 'ready' | 'missing' | 'error'>('loading');
  const [retryNonce, setRetryNonce] = useState(0);
  const { image: heroImage, loading: heroImageLoading } = useDestinationImageState(
    trip?.plan?.destination_title || trip?.destination
  );

  useEffect(() => {
    let cancelled = false;
    setState('loading');
    setTrip(null);
    if (!token) {
      setState('missing');
      document.title = 'Shared itinerary unavailable — Roamly';
      return;
    }

    getSharedTrip(token)
      .then((shared) => {
        if (cancelled) return;
        if (shared) {
          setTrip(shared);
          setState('ready');
          document.title = `${shared.destination || shared.title} — Roamly itinerary`;
        } else {
          setState('missing');
          document.title = 'Shared itinerary unavailable — Roamly';
        }
      })
      .catch(() => {
        if (!cancelled) {
          setState('error');
          document.title = 'Shared itinerary unavailable — Roamly';
        }
      });

    return () => {
      cancelled = true;
    };
  }, [token, retryNonce]);

  if (state === 'loading') {
    return (
      <div className="min-h-screen bg-paper text-ink print:bg-white">
        <SharedHeader />
        <main className="mx-auto max-w-7xl px-4 py-24 text-center sm:px-6 lg:px-8 print:hidden">
          <p className="font-mono text-xs uppercase tracking-[0.16em] text-muted">
            Loading shared itinerary...
          </p>
        </main>
      </div>
    );
  }

  if (!trip || state !== 'ready') {
    const isTransientError = state === 'error';
    return (
      <div className="min-h-screen bg-paper text-ink print:bg-white">
        <SharedHeader />
        <main className="mx-auto max-w-xl px-4 py-24 text-center sm:px-6 print:hidden">
          <h1 className="font-display text-3xl font-semibold text-ink">
            {isTransientError
              ? "We couldn't load this itinerary"
              : "This itinerary isn't available"}
          </h1>
          <p className="mt-3 text-sm leading-relaxed text-muted">
            {isTransientError
              ? 'The server may be waking up or your connection dropped. Your link is probably fine — try again in a moment.'
              : 'The link may have been removed, or sharing was turned off.'}
          </p>
          <div className="mt-6 flex flex-wrap items-center justify-center gap-2.5">
            {isTransientError && (
              <button
                type="button"
                onClick={() => setRetryNonce((nonce) => nonce + 1)}
                className="inline-flex rounded-full border border-terracotta bg-terracotta px-5 py-2.5 text-xs font-semibold text-cream transition hover:bg-[#8F371A]"
              >
                Try again
              </button>
            )}
            <a
              href="/"
              className="inline-flex rounded-full border border-line bg-cream px-5 py-2.5 text-xs font-semibold text-ink transition hover:border-terracotta/40 hover:text-terracotta"
            >
              Go to Roamly
            </a>
          </div>
        </main>
      </div>
    );
  }

  const data: TravelSuccessResponse = {
    success: true,
    thread_id: trip.thread_id || '',
    response_type: 'plan',
    answer: trip.answer || '',
    plan: trip.plan,
    destination: trip.destination,
    flight_results: '',
    itinerary: '',
    followup_suggestions: [],
    llm_calls: trip.llm_calls || 0,
  };

  const query = trip.query || trip.title || trip.destination || 'Trip plan';
  const plan = parseTripResponse(query, data, query);

  return (
    <div className="min-h-screen bg-paper text-ink print:bg-white">
      <SharedHeader />
      <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8 print:hidden">
        <ResultsViewer
          data={data}
          query={query}
          baseQuery={query}
          shareEnabled={false}
          heroImage={heroImage}
          heroImageLoading={heroImageLoading}
        />
      </main>
      <PrintablePlan plan={plan} data={data} />
    </div>
  );
};

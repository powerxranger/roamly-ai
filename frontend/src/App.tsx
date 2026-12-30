import React, { useState, useEffect, useRef } from 'react';
import {
  Send,
  RefreshCw,
  MapPin,
  ShieldAlert,
  Loader2,
  PlusCircle
} from 'lucide-react';
import { Navbar } from './components/Navbar';
import { PlanningRadar } from './components/PlanningRadar';
import { SamplePrompts } from './components/SamplePrompts';
import { TripsDrawer } from './components/TripsDrawer';
import { UserMessageCard } from './components/UserMessageCard';
import { AssistantMessageCard } from './components/AssistantMessageCard';
import { PrintablePlan } from './components/PrintablePlan';
import { ChatMessage, StreamEvent, TravelSuccessResponse } from './types';
import {
  checkHealth,
  planTravelStream,
  ApiError,
  getTrip,
  ensureGuestToken,
  isAbortError,
} from './api';
import { parseTripResponse } from './utils/parser';
import { assignMessageImages } from './utils/messageImages';
import {
  applyStreamEvent,
  completeProgress,
  createInitialProgress,
  getStatusLine,
  interruptProgress,
  showsPipeline,
} from './utils/planningProgress';

const THREAD_STORAGE_KEY = 'roamly_thread_id';

export const App: React.FC = () => {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [query, setQuery] = useState('');
  const [isProcessing, setIsProcessing] = useState(false);
  const [isOnline, setIsOnline] = useState<boolean | null>(null);
  const [progress, setProgress] = useState(createInitialProgress);
  const [error, setError] = useState<string | null>(null);
  const [tripLoadError, setTripLoadError] = useState<{
    message: string;
    threadId: string;
  } | null>(null);
  const [printMessageId, setPrintMessageId] = useState<string | null>(null);
  const [isLoadingTrip, setIsLoadingTrip] = useState(false);
  const [backendNotice, setBackendNotice] = useState<string | null>(null);
  const [threadId, setThreadId] = useState<string | null>(() => {
    try {
      return localStorage.getItem(THREAD_STORAGE_KEY);
    } catch {
      return null;
    }
  });
  const [isTripsOpen, setIsTripsOpen] = useState(false);
  const [healthNonce, setHealthNonce] = useState(0);
  // While the stored trip is being fetched, hold a restoring state instead of
  // flashing the landing hero and then swapping the user into the trip.
  const [isRestoring, setIsRestoring] = useState<boolean>(() => threadId !== null);

  const backendReady = isOnline === true;

  const chatBottomRef = useRef<HTMLDivElement>(null);
  const latestAssistantRef = useRef<HTMLDivElement>(null);
  const followUpInputRef = useRef<HTMLInputElement>(null);
  const shouldFocusInputRef = useRef(false);
  const hydratedRef = useRef(false);
  const hydrationFailedRef = useRef(false);
  const hydratingRef = useRef(threadId !== null);
  const restoreFailuresRef = useRef(0);
  // Invalidates an in-flight trip fetch if the user resets or opens another trip.
  const tripLoadSeqRef = useRef(0);
  const activeRequestRef = useRef<AbortController | null>(null);
  // Until the backend has answered once, a failed health check means it is
  // still cold-starting, not offline. Only report offline after being online.
  const hasBeenOnlineRef = useRef(false);

  // Stop a stream that is still filling the previous conversation. Without
  // this, a request that finishes after "New Trip" appends its answer to the
  // freshly cleared chat and leaves the loading state running.
  const cancelActiveRequest = React.useCallback(() => {
    activeRequestRef.current?.abort();
    activeRequestRef.current = null;
  }, []);

  useEffect(() => () => cancelActiveRequest(), [cancelActiveRequest]);

  // A one-off Save as PDF selection should not override a later browser Ctrl+P.
  useEffect(() => {
    const handleAfterPrint = () => setPrintMessageId(null);
    window.addEventListener('afterprint', handleAfterPrint);
    return () => window.removeEventListener('afterprint', handleAfterPrint);
  }, []);

  // When user has submitted a query or messages exist, switch from centered landing to active chat mode
  const hasStarted = messages.length > 0 || isProcessing || !!error;
  const hasPlanningInput = Boolean(query.trim());
  const pipelineVisible = isProcessing && showsPipeline(progress.phase);

  const printPreview = React.useMemo(() => {
    const candidates = messages.filter(
      (message) =>
        message.role === 'assistant' &&
        message.data &&
        message.data.response_type !== 'conversation' &&
        Boolean(message.data.plan)
    );
    const assistant =
      (printMessageId
        ? candidates.find((message) => message.id === printMessageId)
        : undefined) || candidates[candidates.length - 1];
    if (!assistant?.data) return null;

    const index = messages.indexOf(assistant);
    const queryForPlan =
      [...messages.slice(0, index)].reverse().find((message) => message.role === 'user')?.content || '';
    const baseQuery = messages.find((message) => message.role === 'user')?.content || queryForPlan;

    return {
      plan: parseTripResponse(queryForPlan, assistant.data, baseQuery),
      data: assistant.data,
    };
  }, [messages, printMessageId]);

  // Each visual subject is shown once per thread. Plans own their destination
  // photo; conversational answers own a new food, landmark, market, or hotel
  // subject. Repeating the same photo on a follow-up would be noise.
  const messageImages = React.useMemo(
    () => assignMessageImages(messages),
    [messages]
  );

  // Reopen a saved trip, restoring the full transcript rather than one turn.
  // Resolves true when this load is still the latest one and handled the
  // result, false when a newer load or a reset superseded it.
  const loadTrip = React.useCallback(async (
    tripThreadId: string,
    options: { initial?: boolean } = {}
  ): Promise<boolean> => {
    // Opening another trip replaces the current conversation, so drop any
    // request still streaming into it.
    cancelActiveRequest();
    setIsProcessing(false);
    const loadSeq = ++tripLoadSeqRef.current;

    try {
      const trip = await getTrip(tripThreadId);
      if (loadSeq !== tripLoadSeqRef.current) return false;

      const turns =
        trip.messages && trip.messages.length > 0
          ? trip.messages
          : [
              {
                role: 'user' as const,
                content: trip.query || `Trip to ${trip.destination}`,
                ts: trip.created_at,
              },
              {
                role: 'assistant' as const,
                content: trip.answer || '',
                ts: trip.updated_at,
                response_type: trip.plan ? ('plan' as const) : ('conversation' as const),
                plan: trip.plan,
                llm_calls: trip.llm_calls || 0,
              },
            ];

      const restoredMessages: ChatMessage[] = turns.map((turn, index) => {
        const timestamp = new Date(turn.ts || trip.updated_at);

        if (turn.role === 'user') {
          return {
            id: `restored_user_${trip.thread_id}_${index}`,
            role: 'user' as const,
            content: turn.content,
            timestamp,
          };
        }

        const plan = turn.plan || null;
        const hasConversationImage =
          !plan &&
          Boolean(turn.image_query) &&
          Boolean(turn.image_kind) &&
          turn.image_kind !== 'none';
        const hasConversationExtras =
          !plan &&
          (Boolean(turn.source) ||
            Boolean(turn.followup_suggestions && turn.followup_suggestions.length > 0));

        const data: TravelSuccessResponse | undefined = plan
          ? {
              success: true,
              thread_id: trip.thread_id,
              response_type: 'plan',
              answer: turn.content,
              plan,
              destination: plan.destination_title || trip.destination,
              flight_results: '',
              itinerary: '',
              followup_suggestions:
                turn.followup_suggestions || plan.followup_suggestions || [],
              image_query: turn.image_query,
              image_kind: turn.image_kind,
              source: turn.source || null,
              llm_calls: turn.llm_calls ?? trip.llm_calls ?? 0,
            }
          : hasConversationImage || hasConversationExtras
          ? {
              success: true,
              thread_id: trip.thread_id,
              response_type: 'conversation',
              answer: turn.content,
              destination: trip.destination,
              flight_results: '',
              itinerary: '',
              followup_suggestions: turn.followup_suggestions || [],
              image_query: turn.image_query,
              image_kind: turn.image_kind,
              source: turn.source || null,
              llm_calls: turn.llm_calls ?? trip.llm_calls ?? 0,
            }
          : undefined;

        return {
          id: `restored_assistant_${trip.thread_id}_${index}`,
          role: 'assistant' as const,
          content: turn.content,
          data,
          timestamp,
        };
      });

      setThreadId(trip.thread_id);
      setMessages(restoredMessages);
      setError(null);
      setTripLoadError(null);
      setIsTripsOpen(false);
      setIsRestoring(false);
      hydratingRef.current = false;
      hydrationFailedRef.current = false;
      restoreFailuresRef.current = 0;
      return true;
    } catch (err) {
      if (loadSeq !== tripLoadSeqRef.current) return false;
      // A stored thread may not have a saved plan (e.g. a chat-only reply).
      if (err instanceof ApiError && err.status === 404) {
        if (options.initial) {
          setThreadId(null);
          setMessages([]);
          setError(null);
          setIsRestoring(false);
          hydratingRef.current = false;
          restoreFailuresRef.current = 0;
          return true;
        }
        throw err;
      }
      throw err;
    }
  }, [cancelActiveRequest]);

  const recordRestoreFailure = React.useCallback((failedThreadId: string) => {
    restoreFailuresRef.current += 1;
    if (restoreFailuresRef.current >= 3) {
      hydrationFailedRef.current = false;
      hydratingRef.current = false;
      setIsRestoring(false);
      // Never leave a stale thread id behind: the next new prompt must start
      // a fresh thread, while Try again uses the id stored in the error.
      setThreadId(null);
      setMessages([]);
      setError(null);
      setPrintMessageId(null);
      setTripLoadError({
        threadId: failedThreadId,
        message:
          'Could not restore your last trip. Check your connection and try again.',
      });
      return;
    }
    hydrationFailedRef.current = true;
    setHealthNonce((nonce) => nonce + 1);
  }, []);

  // Keep the active thread id across refreshes so a reload can resume it.
  useEffect(() => {
    try {
      if (threadId) {
        localStorage.setItem(THREAD_STORAGE_KEY, threadId);
      } else {
        localStorage.removeItem(THREAD_STORAGE_KEY);
      }
    } catch {
      // Storage is best effort (private mode, quota).
    }
  }, [threadId]);

  // On first load, restore the last trip instead of showing an empty chat.
  useEffect(() => {
    if (hydratedRef.current) return;
    hydratedRef.current = true;

    if (threadId) {
      hydrationFailedRef.current = false;
      hydratingRef.current = true;
      restoreFailuresRef.current = 0;
      setIsRestoring(true);
      const initialThreadId = threadId;
      void loadTrip(initialThreadId, { initial: true }).catch(() => {
        // The health poll retries the restore with backoff.
        recordRestoreFailure(initialThreadId);
      });
    } else {
      setIsRestoring(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const checkBackend = React.useCallback(async (): Promise<boolean> => {
    try {
      const health = await checkHealth();
      if (health.ready === false) {
        const missing = health.missing?.length
          ? health.missing.join(', ')
          : 'required server configuration';
        setBackendNotice(`Roamly is not ready to plan yet — missing ${missing}.`);
        setIsOnline(false);
        return false;
      }
      const storageDegraded = health.status !== 'ok';
      setBackendNotice(
        storageDegraded
          ? 'Roamly can plan, but trip history storage is temporarily degraded.'
          : null
      );
      hasBeenOnlineRef.current = true;
      setIsOnline(true);
      return true;
    } catch {
      setBackendNotice(null);
      setIsOnline(hasBeenOnlineRef.current ? false : null);
      return false;
    }
  }, []);

  // Wake the backend and keep its status fresh. While it is cold-starting,
  // retry quickly (2s -> 5s) so sending unlocks as soon as it is reachable.
  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    let delay = 2000;
    let inFlight = false;

    const poll = async () => {
      if (cancelled || inFlight) return;
      inFlight = true;
      const ready = await checkBackend();
      if (!cancelled && ready && hydrationFailedRef.current && threadId) {
        hydrationFailedRef.current = false;
        try {
          await loadTrip(threadId, { initial: hydratingRef.current });
        } catch {
          recordRestoreFailure(threadId);
        }
      }
      inFlight = false;
      if (cancelled) return;

      delay = ready
        ? hydrationFailedRef.current
          ? 3000
          : 60000
        : Math.min(delay * 2, 5000);
      timer = window.setTimeout(poll, delay);
    };

    const onVisibilityChange = () => {
      if (document.visibilityState !== 'visible') return;
      window.clearTimeout(timer);
      delay = 2000;
      void poll();
    };

    void poll();
    document.addEventListener('visibilitychange', onVisibilityChange);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisibilityChange);
    };
  }, [checkBackend, healthNonce, threadId, loadTrip, recordRestoreFailure]);

  // Mint the guest profile only once the API is up, so the first send does
  // not spend extra seconds on cold-start failures.
  useEffect(() => {
    if (isOnline !== true) return;
    void ensureGuestToken().catch(() => {
      // Requests retry / surface an error when the user acts.
    });
  }, [isOnline]);

  // Keep the progress visible while planning; once an answer lands, land the
  // reader at the top of that answer instead of the bottom of a long plan.
  const lastMessage = messages[messages.length - 1];
  useEffect(() => {
    if (!lastMessage) return;
    if (lastMessage.role === 'assistant' && !isProcessing) {
      latestAssistantRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    } else {
      chatBottomRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages.length, isProcessing, pipelineVisible, lastMessage?.id, lastMessage?.role]);

  // After an answer lands, put the cursor back in the follow-up box so the
  // user can keep the conversation going without reaching for the mouse.
  useEffect(() => {
    if (isProcessing || !shouldFocusInputRef.current) return;
    shouldFocusInputRef.current = false;
    followUpInputRef.current?.focus({ preventScroll: true });
  }, [isProcessing, messages.length]);

  const handleResetTrip = () => {
    // Cancel the in-flight request first so its late answer cannot land in the
    // new, empty trip (and so the loading state clears immediately).
    cancelActiveRequest();
    // Abandon any in-flight restoration so its response cannot land after the
    // user has chosen to start fresh.
    tripLoadSeqRef.current += 1;
    hydrationFailedRef.current = false;
    hydratingRef.current = false;
    restoreFailuresRef.current = 0;
    setIsRestoring(false);
    setIsLoadingTrip(false);
    setMessages([]);
    setError(null);
    setTripLoadError(null);
    setPrintMessageId(null);
    setQuery('');
    setThreadId(null);
    setProgress(createInitialProgress());
    setIsProcessing(false);
    setIsTripsOpen(false);
  };

  const handleTripDeleted = (deletedThreadId: string) => {
    // Deleting the trip currently on screen should return to the home state.
    if (deletedThreadId === threadId) {
      handleResetTrip();
    }
  };

  const handlePlanTrip = async (customQuery?: string, isRetry: boolean = false) => {
    const textToSubmit = (customQuery || query).trim();
    // Never send a request into a sleeping host; the UI also disables every
    // send control, and this guard covers Enter/submit races.
    if (!textToSubmit || isProcessing || !backendReady) return;

    setError(null);
    setTripLoadError(null);
    setIsProcessing(true);
    setQuery(''); // Clear input for next prompt

    const controller = new AbortController();
    activeRequestRef.current = controller;

    if (!isRetry) {
      const newUserMessage: ChatMessage = {
        id: `user_${Date.now()}`,
        role: 'user',
        content: textToSubmit,
        timestamp: new Date(),
      };
      setMessages(prev => [...prev, newUserMessage]);
    }

    // Nothing is claimed about the request until the router classifies it.
    setProgress(createInitialProgress());

    try {
      const handleStreamEvent = (streamEvent: StreamEvent) => {
        setProgress(prev => applyStreamEvent(prev, streamEvent));
      };

      const response = await planTravelStream(
        {
          message: textToSubmit,
          thread_id: threadId,
        },
        handleStreamEvent,
        controller.signal
      );

      // The request may have finished just after being cancelled or replaced;
      // ignore the stale result rather than writing it into the new trip.
      if (controller.signal.aborted || activeRequestRef.current !== controller) {
        return;
      }

      setProgress(completeProgress);
      setThreadId(response.thread_id);

      const newAssistantMessage: ChatMessage = {
        id: `assistant_${Date.now()}`,
        role: 'assistant',
        content: response.answer,
        data: response,
        timestamp: new Date(),
      };

      setMessages(prev => [...prev, newAssistantMessage]);
      // Return the user straight to the composer for a follow-up.
      shouldFocusInputRef.current = true;

    } catch (err: unknown) {
      // Cancelled requests are expected when starting a new trip or opening
      // another one; they must not surface as planning errors.
      if (isAbortError(err) || controller.signal.aborted) {
        return;
      }

      let message = 'An unexpected error occurred while creating your travel plan.';
      if (err instanceof ApiError) {
        message = err.message;
        if ([0, 502, 503, 504].includes(err.status)) {
          // The host may have spun down mid-request; show connecting while we
          // re-check and wake it.
          setIsOnline(null);
          setHealthNonce((nonce) => nonce + 1);
        }
      } else if (err instanceof Error) {
        message = err.message;
      }

      setError(message);
      setProgress(interruptProgress);
    } finally {
      // Only the request that is still current may clear the loading state.
      if (activeRequestRef.current === controller) {
        activeRequestRef.current = null;
        setIsProcessing(false);
      }
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement | HTMLInputElement>) => {
    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handlePlanTrip();
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-paper font-sans text-ink relative isolate print:bg-white">

      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-[60] focus:rounded-full focus:bg-cream focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-ink focus:shadow-paper"
      >
        Skip to main content
      </a>

      {/* Warm ambient wash (kept behind content so text stays crisp) */}
      <div className="-z-10 pointer-events-none fixed inset-x-0 top-0 h-64 bg-gradient-to-b from-marigold/10 via-paper/70 to-transparent" />

      {/* Soft sunlit glow behind the hero */}
      <div
        aria-hidden="true"
        className="-z-10 pointer-events-none absolute inset-x-0 top-16 mx-auto h-[30rem] max-w-4xl"
        style={{
          background:
            'radial-gradient(ellipse at center, rgba(233, 162, 59, 0.10) 0%, rgba(233, 162, 59, 0.04) 38%, transparent 70%)',
        }}
      />

      {/* Navigation */}
      <Navbar
        isOnline={isOnline}
        onOpenTrips={() => setIsTripsOpen(true)}
      />

      {/* Saved Trips Drawer */}
      <TripsDrawer
        isOpen={isTripsOpen}
        onClose={() => setIsTripsOpen(false)}
        onTripDeleted={handleTripDeleted}
        onSelectTrip={(id) => {
          setTripLoadError(null);
          // User selection cancels any pending background hydration retry and
          // closes the drawer so loading/errors are visible in the main view.
          hydrationFailedRef.current = false;
          hydratingRef.current = false;
          restoreFailuresRef.current = 0;
          setIsRestoring(false);
          setIsLoadingTrip(true);
          setIsTripsOpen(false);
          void loadTrip(id)
            .catch((err) => {
              setTripLoadError({
                threadId: id,
                message:
                  err instanceof ApiError
                    ? err.message
                    : 'Could not open that saved trip. Please try again.',
              });
            })
            .finally(() => setIsLoadingTrip(false));
        }}
      />

      {/* Main Content Area */}
      <main
        id="main-content"
        tabIndex={-1}
        aria-label="Trip planner"
        aria-busy={isProcessing}
        className={`flex-1 max-w-7xl mx-auto w-full px-4 sm:px-6 lg:px-8 transition-all duration-500 scroll-mt-24 outline-none print:hidden ${
          hasStarted ? 'py-6 sm:py-8 pb-36' : 'flex flex-col items-center justify-center min-h-[calc(100vh-5rem)] py-12'
        }`}
      >

        {tripLoadError && (
          <div
            role="alert"
            className="mx-auto mb-6 flex max-w-3xl items-start gap-3 rounded-2xl border border-terracotta/30 bg-terracotta/[0.06] p-4 text-ink shadow-paper"
          >
            <ShieldAlert className="mt-0.5 h-5 w-5 flex-shrink-0 text-terracotta" />
            <div className="flex-1 text-xs sm:text-sm">
              <div className="font-display text-base font-semibold text-terracotta">
                Couldn&apos;t open that trip
              </div>
              <p className="mt-0.5 leading-relaxed text-muted">{tripLoadError.message}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => {
                    const failedId = tripLoadError.threadId;
                    setTripLoadError(null);
                    void loadTrip(failedId).catch((err) => {
                      setTripLoadError({
                        threadId: failedId,
                        message:
                          err instanceof ApiError
                            ? err.message
                            : 'Could not open that saved trip. Please try again.',
                      });
                    });
                  }}
                  className="inline-flex items-center gap-1.5 rounded-full border border-terracotta/30 bg-terracotta/10 px-3 py-1.5 text-xs font-semibold text-terracotta transition hover:bg-terracotta/15"
                >
                  <RefreshCw className="h-3 w-3" />
                  <span>Try again</span>
                </button>
                <button
                  type="button"
                  onClick={() => setTripLoadError(null)}
                  className="rounded-full border border-line bg-cream px-3 py-1.5 text-xs font-semibold text-muted transition hover:text-ink"
                >
                  Dismiss
                </button>
                <button
                  type="button"
                  onClick={handleResetTrip}
                  className="rounded-full border border-line bg-cream px-3 py-1.5 text-xs font-semibold text-muted transition hover:text-ink"
                >
                  Start a new trip
                </button>
              </div>
            </div>
          </div>
        )}

        {backendNotice && (
          <div
            role="status"
            className="mx-auto mb-6 flex max-w-3xl items-start gap-2 rounded-2xl border border-marigold/40 bg-marigold/10 p-3.5 text-xs text-ink shadow-paper sm:text-sm"
          >
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-[#8A5A00]" />
            <span>{backendNotice}</span>
          </div>
        )}

        {/* ==================================================================== */}
        {/* SCENARIO A: INITIAL CENTERED HERO & INPUT (Clean, like ChatGPT/Perplexity) */}
        {/* ==================================================================== */}
        {isLoadingTrip ? (
          <div
            role="status"
            aria-live="polite"
            className="flex w-full max-w-md mx-auto flex-col items-center justify-center gap-3 text-center"
          >
            <Loader2 className="h-6 w-6 animate-spin text-terracotta" aria-hidden="true" />
            <p className="font-display text-2xl font-semibold tracking-tight text-ink">
              Opening your trip…
            </p>
          </div>
        ) : isRestoring ? (
          <div
            role="status"
            aria-live="polite"
            className="flex w-full max-w-md mx-auto flex-col items-center justify-center gap-4 text-center animate-in fade-in duration-300"
          >
            <Loader2 className="h-6 w-6 animate-spin text-terracotta" aria-hidden="true" />
            <div className="space-y-1.5">
              <p className="font-display text-2xl font-semibold tracking-tight text-ink">
                Restoring your trip…
              </p>
              <p className="text-sm text-muted">
                Picking up where you left off. This can take a moment if the server is waking up.
              </p>
            </div>
            <button
              type="button"
              onClick={handleResetTrip}
              className="inline-flex items-center gap-1.5 rounded-full border border-line bg-cream px-3.5 py-2 text-xs font-semibold text-ink shadow-paper transition hover:border-terracotta/40 hover:text-terracotta"
            >
              <PlusCircle className="h-3.5 w-3.5 text-terracotta" />
              <span>Start a new trip</span>
            </button>
          </div>
        ) : !hasStarted ? (
          <div className="w-full max-w-3xl mx-auto space-y-8 text-center animate-in fade-in zoom-in-95 duration-500">

            {/* Hero Brand & Headline */}
            <div className="space-y-5">
              <div className="inline-flex items-center gap-2 rounded-full border border-terracotta/25 bg-terracotta/5 px-3.5 py-1.5 text-xs font-semibold text-terracotta">
                <span className="h-1.5 w-1.5 rounded-full bg-marigold" />
                <span>Made for the way you travel</span>
              </div>

              <h1 className="font-display text-4xl font-semibold leading-[1.05] tracking-tight text-ink sm:text-6xl lg:text-7xl">
                Travel, thoughtfully <span className="italic text-terracotta">planned.</span>
              </h1>

              <p className="mx-auto max-w-xl text-sm leading-relaxed text-muted sm:text-base">
                Tell us where you're dreaming of. We'll think through the trains, flights, stays,
                weather, and all the little details in between.
              </p>
              <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-muted">
                Trains · Road trips · Long weekends
              </p>

              <svg
                aria-hidden="true"
                viewBox="0 0 220 20"
                fill="none"
                className="mx-auto mt-1 h-5 w-44 text-terracotta/40"
              >
                <path
                  d="M3 16C40 4 70 19 108 10s74-6 109 0"
                  stroke="currentColor"
                  strokeWidth="1.2"
                  strokeLinecap="round"
                  strokeDasharray="2 6"
                />
                <circle cx="3" cy="16" r="2.2" fill="currentColor" />
                <circle cx="217" cy="10" r="2.2" fill="currentColor" />
              </svg>
            </div>

            {/* Centered Input Box */}
            <div className="w-full">
              <form
                onSubmit={(e) => { e.preventDefault(); handlePlanTrip(); }}
                className="rounded-2xl border border-line bg-cream p-3 text-left shadow-paper transition-all focus-within:border-terracotta/50 focus-within:ring-2 focus-within:ring-terracotta/10 sm:p-4"
              >
                <div className="relative">
                  <textarea
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    onKeyDown={handleKeyDown}
                    disabled={isProcessing}
                    rows={3}
                    placeholder="Where do you want to go? Describe your dates, duration, budget, and what you enjoy..."
                    aria-label="Describe your trip"
                    className="w-full resize-none bg-transparent pr-12 text-sm leading-relaxed text-ink placeholder:text-muted focus:outline-none sm:text-base"
                  />
                </div>

                <div className="mt-2 flex items-center justify-between gap-3 border-t border-line pt-3">
                  {!backendReady ? (
                    <div
                      role="status"
                      aria-live="polite"
                      className="flex min-w-0 items-center gap-2 text-xs text-muted"
                    >
                      <Loader2 className="h-3.5 w-3.5 flex-shrink-0 animate-spin text-marigold" aria-hidden="true" />
                      <span className="truncate">
                        Waiting for the server to be ready. You can draft your trip; sending unlocks once it's online.
                      </span>
                    </div>
                  ) : (
                    <div className="hidden items-center gap-2 text-xs text-muted sm:flex">
                      <MapPin className="h-3.5 w-3.5 text-terracotta" />
                      <span>
                        Press{' '}
                        <kbd className="rounded-md border border-line bg-paper px-2 py-0.5 font-mono text-[10px] text-muted">
                          Enter
                        </kbd>{' '}
                        to plan
                      </span>
                    </div>
                  )}

                  <button
                    type="submit"
                    disabled={!hasPlanningInput || isProcessing || !backendReady}
                    className="ml-auto inline-flex flex-shrink-0 items-center gap-2 rounded-xl bg-terracotta px-6 py-2.5 text-xs font-semibold text-cream shadow-lg shadow-terracotta/20 transition-all duration-200 hover:bg-[#8F371A] disabled:cursor-not-allowed disabled:bg-transparent disabled:text-muted disabled:shadow-none disabled:ring-1 disabled:ring-inset disabled:ring-line sm:text-sm"
                  >
                    {isProcessing ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        <span>Planning Trip...</span>
                      </>
                    ) : !backendReady ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        <span>Waking server...</span>
                      </>
                    ) : (
                      <>
                        <Send className="h-4 w-4" />
                        <span>Plan Trip</span>
                      </>
                    )}
                  </button>
                </div>
              </form>

              {/* Sample Prompts */}
              <div className="mt-6 text-left">
                <SamplePrompts
                  onSelectPrompt={(selected) => handlePlanTrip(selected)}
                  disabled={isProcessing || !backendReady}
                />
              </div>
            </div>

          </div>
        ) : (
          /* ==================================================================== */
          /* SCENARIO B: ACTIVE CONVERSATION STATE (Multi-turn chat feed)          */
          /* ==================================================================== */
          <div className="space-y-8 animate-in fade-in duration-300">

            {/* Top Toolbar */}
            <div className="flex items-center justify-between gap-4 pb-1">
              <button
                type="button"
                onClick={handleResetTrip}
                className="inline-flex items-center gap-1.5 rounded-full border border-line bg-cream px-3.5 py-2 text-xs font-semibold text-ink shadow-paper transition hover:border-terracotta/40 hover:text-terracotta"
              >
                <PlusCircle className="h-3.5 w-3.5 text-terracotta" />
                <span>New Trip</span>
              </button>
            </div>

            {/* Conversation Messages Feed */}
            <div className="space-y-8 max-w-5xl mx-auto w-full">
              {messages.map((message, index) => {
                if (message.role === 'user') {
                  return (
                    <UserMessageCard
                      key={message.id}
                      content={message.content}
                      timestamp={message.timestamp}
                    />
                  );
                }

                // Assistant Message: identify the preceding user query and initial query
                const precedingUserQuery = messages
                  .slice(0, index)
                  .reverse()
                  .find(m => m.role === 'user')?.content || message.content;
                const initialQuery = messages.find(m => m.role === 'user')?.content || precedingUserQuery;

                const isLatestAssistant = index === messages.length - 1;
                return (
                  <div
                    key={message.id}
                    ref={isLatestAssistant ? latestAssistantRef : undefined}
                    className="scroll-mt-24"
                  >
                    <AssistantMessageCard
                      content={message.content}
                      data={message.data}
                      query={precedingUserQuery}
                      baseQuery={initialQuery}
                      timestamp={message.timestamp}
                      onSelectPrompt={(prompt) => handlePlanTrip(prompt)}
                      onPrint={() => setPrintMessageId(message.id)}
                      image={messageImages.get(message.id)}
                    />
                  </div>
                );
              })}

              {/* Live progress. A card of research steps only when the planning
                  pipeline really runs; plain replies get a one-line status. */}
              {pipelineVisible ? (
                <div className="animate-in fade-in duration-300">
                  <PlanningRadar tasks={progress.tasks} />
                </div>
              ) : (
                isProcessing && (
                  <p
                    role="status"
                    aria-live="polite"
                    className="flex animate-in fade-in items-center gap-2.5 px-2 text-xs text-muted duration-200 sm:text-sm"
                  >
                    <Loader2 className="h-4 w-4 animate-spin text-terracotta" aria-hidden="true" />
                    <span>{getStatusLine(progress.phase)}</span>
                  </p>
                )
              )}

              {/* Error Alert Card */}
              {error && (
                <div
                  role="alert"
                  aria-live="assertive"
                  className="flex items-start gap-3 rounded-2xl border border-terracotta/30 bg-terracotta/[0.06] p-5 text-ink shadow-paper"
                >
                  <ShieldAlert className="mt-0.5 h-5 w-5 flex-shrink-0 text-terracotta" />
                  <div className="flex-1 text-xs sm:text-sm">
                    <div className="mb-0.5 font-display text-base font-semibold text-terracotta">Planning interrupted</div>
                    <p className="leading-relaxed text-muted">{error}</p>
                    <button
                      type="button"
                      disabled={!backendReady}
                      onClick={() => {
                        const lastUserMsg = [...messages].reverse().find(m => m.role === 'user');
                        if (lastUserMsg) handlePlanTrip(lastUserMsg.content, true);
                      }}
                      className="mt-3 inline-flex items-center gap-1.5 rounded-full border border-terracotta/30 bg-terracotta/10 px-3 py-1.5 text-xs font-semibold text-terracotta transition hover:bg-terracotta/15 disabled:cursor-not-allowed disabled:border-line disabled:bg-paper disabled:text-muted"
                    >
                      <RefreshCw className="h-3 w-3" />
                      <span>Retry Request</span>
                    </button>
                  </div>
                </div>
              )}

              {/* Auto-scroll anchor */}
              <div ref={chatBottomRef} />
            </div>

          </div>
        )}

      </main>

      {printPreview && <PrintablePlan plan={printPreview.plan} data={printPreview.data} />}

      {/* ==================================================================== */}
      {/* FLOATING BOTTOM CHAT DOCK (Always available when conversation is active) */}
      {/* ==================================================================== */}
      {hasStarted && (
        <div className="fixed bottom-4 sm:bottom-6 left-1/2 -translate-x-1/2 w-full max-w-3xl px-4 z-40 animate-in slide-in-from-bottom-6 duration-300 print:hidden">
          {!backendReady && (
            <p
              role="status"
              aria-live="polite"
              className="mb-2 text-center text-[11px] text-muted"
            >
              Server is waking up. Sending unlocks once it's online.
            </p>
          )}
          <form
            onSubmit={(e) => { e.preventDefault(); handlePlanTrip(); }}
            className="flex items-center gap-2 rounded-full border border-line bg-cream p-2 shadow-paper transition focus-within:ring-2 focus-within:ring-terracotta/20 sm:p-2.5"
          >
            <input
              ref={followUpInputRef}
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={handleKeyDown}
              disabled={isProcessing}
              placeholder={
                isProcessing
                  ? "Working on your request..."
                  : !backendReady
                  ? "Server is waking up — you can draft your follow-up..."
                  : "Ask a follow-up question... e.g. 'Add a day trip to Nara on Day 4' or 'Switch to boutique stays under $200/night'"
              }
              aria-label="Ask a follow-up question"
              className="flex-1 bg-transparent px-3 py-1.5 text-xs text-ink placeholder:text-muted focus:outline-none sm:text-sm"
            />

            <button
              type="submit"
              disabled={!query.trim() || isProcessing || !backendReady}
              aria-label={
                isProcessing
                  ? 'Planning your trip'
                  : !backendReady
                  ? 'Waiting for the server to wake up'
                  : 'Send message'
              }
              className="flex-shrink-0 inline-flex items-center justify-center rounded-full bg-terracotta p-2.5 text-cream shadow-md shadow-terracotta/20 transition hover:bg-[#8F371A] disabled:cursor-not-allowed disabled:bg-transparent disabled:text-muted disabled:shadow-none disabled:ring-1 disabled:ring-inset disabled:ring-line sm:px-4 sm:py-2"
            >
              {isProcessing ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <>
                  <Send className="h-4 w-4 sm:mr-1.5" />
                  <span className="hidden sm:inline">Send</span>
                </>
              )}
            </button>
          </form>
        </div>
      )}

      {/* Footer */}
      {!hasStarted && !isRestoring && (
        <footer className="border-t border-line bg-paper/80 py-6 text-center text-xs text-muted print:hidden">
          <p>
            © {new Date().getFullYear()} Roamly. All rights reserved.
          </p>
        </footer>
      )}

    </div>
  );
};

export default App;

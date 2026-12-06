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
import { TechSpecsDrawer } from './components/TechSpecsDrawer';
import { TripsDrawer } from './components/TripsDrawer';
import { UserMessageCard } from './components/UserMessageCard';
import { AssistantMessageCard } from './components/AssistantMessageCard';
import { PlannerTask, ChatMessage, StreamEvent, TravelSuccessResponse } from './types';
import { checkHealth, planTravelStream, ApiError, getTrip, ensureGuestToken } from './api';

const THREAD_STORAGE_KEY = 'roamly_thread_id';

const INITIAL_PLANNING_TASKS: PlannerTask[] = [
  {
    id: 'flight_scout',
    label: 'Flights',
    sublabel: 'Searching routes, airports, and airfares',
    icon: 'flight',
    status: 'pending',
    technicalRole: 'Remote Tavily MCP',
  },
  {
    id: 'stays_curator',
    label: 'Hotels & Stays',
    sublabel: 'Finding hotels, boutique stays, and nightly rates',
    icon: 'hotel',
    status: 'pending',
    technicalRole: 'Remote Tavily MCP',
  },
  {
    id: 'climate_intel',
    label: 'Weather & Packing',
    sublabel: 'Checking weather forecast and packing essentials',
    icon: 'weather',
    status: 'pending',
    technicalRole: 'Local Stdio FastMCP',
  },
  {
    id: 'journey_architect',
    label: 'Itinerary & Trip Plan',
    sublabel: 'Building day-by-day schedules, overview, and estimated budget',
    icon: 'itinerary',
    status: 'pending',
    technicalRole: 'LangGraph Barrier Fan-In',
  },
];

const FOLLOWUP_PLANNING_TASKS: PlannerTask[] = [
  {
    id: 'supervisor_router',
    label: 'Supervisor Router',
    sublabel: 'Analyzing intent and selecting execution path',
    icon: 'itinerary',
    status: 'in_progress',
    technicalRole: 'LangGraph Conditional Router',
  },
  {
    id: 'specialist_scout',
    label: 'Advisor & Specialist',
    sublabel: 'Searching live recommendations and active itinerary context',
    icon: 'itinerary',
    status: 'pending',
    technicalRole: 'Context-Grounded Advisor',
  },
  {
    id: 'synthesis_response',
    label: 'Tailored Response',
    sublabel: 'Formulating focused travel recommendations',
    icon: 'weather',
    status: 'pending',
    technicalRole: 'State Reducer & Advisor',
  },
];

export const App: React.FC = () => {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [query, setQuery] = useState('');
  const [isProcessing, setIsProcessing] = useState(false);
  const [isOnline, setIsOnline] = useState<boolean | null>(null);
  const [tasks, setTasks] = useState<PlannerTask[]>(INITIAL_PLANNING_TASKS);
  const [error, setError] = useState<string | null>(null);
  const [threadId, setThreadId] = useState<string | null>(() => {
    try {
      return localStorage.getItem(THREAD_STORAGE_KEY);
    } catch {
      return null;
    }
  });
  const [isTechSpecsOpen, setIsTechSpecsOpen] = useState(false);
  const [isTripsOpen, setIsTripsOpen] = useState(false);

  const chatBottomRef = useRef<HTMLDivElement>(null);
  const hydratedRef = useRef(false);

  // When user has submitted a query or messages exist, switch from centered landing to active chat mode
  const hasStarted = messages.length > 0 || isProcessing || !!error;
  const hasPlanningInput = Boolean(query.trim());

  const latestAssistantMessage = [...messages].reverse().find(m => m.role === 'assistant');
  const latestResults = latestAssistantMessage?.data;

  // Reopen a saved trip, restoring the full transcript rather than one turn.
  const loadTrip = React.useCallback(async (tripThreadId: string) => {
    try {
      const trip = await getTrip(tripThreadId);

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
        const data: TravelSuccessResponse | undefined = plan
          ? {
              success: true,
              thread_id: trip.thread_id,
              response_type: 'plan',
              answer: turn.content,
              plan,
              destination: plan.destination_title || trip.destination,
              flight_results: '',
              hotel_results: '',
              weather_results: '',
              itinerary: '',
              followup_suggestions: plan.followup_suggestions || [],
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
      setIsTripsOpen(false);
    } catch (err) {
      // A stored thread may not have a saved plan (e.g. a chat-only reply).
      if (err instanceof ApiError && err.status === 404) {
        setThreadId(null);
        return;
      }
      throw err;
    }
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
      void loadTrip(threadId).catch(() => {
        // Ignore: the thread may not have a finished plan yet.
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Create the browser-scoped guest profile before the first protected call.
  useEffect(() => {
    void ensureGuestToken().catch(() => {
      // Requests retry / surface an error when the user acts.
    });
  }, []);

  // Poll backend health on initial load and every 60s
  useEffect(() => {
    let mounted = true;

    const verifyBackend = async () => {
      try {
        const health = await checkHealth();
        if (mounted) {
          setIsOnline(health.ready && health.status === 'ok');
        }
      } catch {
        if (mounted) {
          setIsOnline(false);
        }
      }
    };

    verifyBackend();
    const interval = setInterval(verifyBackend, 60000);

    return () => {
      mounted = false;
      clearInterval(interval);
    };
  }, []);

  // Smooth scroll to bottom on new messages or when processing starts
  useEffect(() => {
    if (messages.length > 0 || isProcessing) {
      chatBottomRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages.length, isProcessing]);

  const handleResetTrip = () => {
    setMessages([]);
    setError(null);
    setQuery('');
    setThreadId(null);
    setTasks(INITIAL_PLANNING_TASKS);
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
    if (!textToSubmit || isProcessing) return;

    setError(null);
    setIsProcessing(true);
    setQuery(''); // Clear input for next prompt

    // A follow-up requires an existing assistant plan/response and thread context
    const isFollowUp = messages.some(m => m.role === 'assistant') && Boolean(threadId);

    if (!isRetry) {
      const newUserMessage: ChatMessage = {
        id: `user_${Date.now()}`,
        role: 'user',
        content: textToSubmit,
        timestamp: new Date(),
      };
      setMessages(prev => [...prev, newUserMessage]);
    }

    if (isFollowUp) {
      setTasks(FOLLOWUP_PLANNING_TASKS.map(t =>
        t.id === 'supervisor_router' ? { ...t, status: 'in_progress' } : { ...t, status: 'pending' }
      ));
    } else {
      setTasks([
        { ...INITIAL_PLANNING_TASKS[0], status: 'in_progress' },
        { ...INITIAL_PLANNING_TASKS[1], status: 'in_progress' },
        { ...INITIAL_PLANNING_TASKS[2], status: 'in_progress' },
        { ...INITIAL_PLANNING_TASKS[3], status: 'pending' },
      ]);
    }

    try {
      const handleStreamEvent = (streamEvent: StreamEvent) => {
        if (streamEvent.event === 'node_complete') {
          const node = streamEvent.node;
          if (node === 'router_agent') {
            setTasks(prev => prev.map(t =>
              t.id === 'supervisor_router'
                ? { ...t, status: 'completed' }
                : t.id === 'specialist_scout'
                ? { ...t, status: 'in_progress' }
                : t
            ));
          } else if (node === 'scout_fanout') {
            setTasks(prev => prev.map(t =>
              ['flight_scout', 'stays_curator', 'climate_intel'].includes(t.id)
                ? { ...t, status: 'in_progress' }
                : t
            ));
          } else if (node === 'flight_agent') {
            setTasks(prev => {
              const next = prev.map(t => t.id === 'flight_scout' ? { ...t, status: 'completed' as const } : t);
              const remaining = next.filter(t => ['stays_curator', 'climate_intel'].includes(t.id) && t.status !== 'completed');
              if (remaining.length === 0) {
                return next.map(t => t.id === 'journey_architect' ? { ...t, status: 'in_progress' as const } : t);
              }
              return next;
            });
          } else if (node === 'hotel_agent') {
            setTasks(prev => {
              const next = prev.map(t => t.id === 'stays_curator' ? { ...t, status: 'completed' as const } : t);
              const remaining = next.filter(t => ['flight_scout', 'climate_intel'].includes(t.id) && t.status !== 'completed');
              if (remaining.length === 0) {
                return next.map(t => t.id === 'journey_architect' ? { ...t, status: 'in_progress' as const } : t);
              }
              return next;
            });
          } else if (node === 'weather_agent') {
            setTasks(prev => {
              const next = prev.map(t => t.id === 'climate_intel' ? { ...t, status: 'completed' as const } : t);
              const remaining = next.filter(t => ['flight_scout', 'stays_curator'].includes(t.id) && t.status !== 'completed');
              if (remaining.length === 0) {
                return next.map(t => t.id === 'journey_architect' ? { ...t, status: 'in_progress' as const } : t);
              }
              return next;
            });
          } else if (node === 'itinerary_agent') {
            setTasks(prev => prev.map(t =>
              t.id === 'journey_architect' ? { ...t, status: 'completed' } : t
            ));
          } else if (node === 'advisor_agent') {
            setTasks(prev => prev.map(t =>
              t.id === 'specialist_scout' || t.id === 'synthesis_response'
                ? { ...t, status: 'completed' }
                : t
            ));
          } else if (node === 'guardrail_agent') {
            setTasks(prev => prev.map(t => ({ ...t, status: 'completed' })));
          }
        }
      };

      const response = await planTravelStream(
        {
          message: textToSubmit,
          thread_id: threadId,
        },
        handleStreamEvent
      );

      // All planning tasks complete
      setTasks(prev => prev.map(t => ({ ...t, status: 'completed' })));
      setThreadId(response.thread_id);

      const newAssistantMessage: ChatMessage = {
        id: `assistant_${Date.now()}`,
        role: 'assistant',
        content: response.answer,
        data: response,
        timestamp: new Date(),
      };

      setMessages(prev => [...prev, newAssistantMessage]);

    } catch (err: unknown) {
      let message = 'An unexpected error occurred while creating your travel plan.';
      if (err instanceof ApiError) {
        message = err.message;
      } else if (err instanceof Error) {
        message = err.message;
      }

      setError(message);
      setTasks(prev => prev.map(t =>
        t.status === 'in_progress' ? { ...t, status: 'failed' } : t
      ));
    } finally {
      setIsProcessing(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement | HTMLInputElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handlePlanTrip();
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-paper font-sans text-ink relative isolate">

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
        llmCalls={latestResults?.llm_calls}
        onOpenSpecs={() => setIsTechSpecsOpen(true)}
        onOpenTrips={() => setIsTripsOpen(true)}
      />

      {/* Technical Architecture Drawer */}
      <TechSpecsDrawer
        isOpen={isTechSpecsOpen}
        onClose={() => setIsTechSpecsOpen(false)}
        llmCalls={latestResults?.llm_calls ?? 0}
        threadId={threadId || undefined}
      />

      {/* Saved Trips Drawer */}
      <TripsDrawer
        isOpen={isTripsOpen}
        onClose={() => setIsTripsOpen(false)}
        onTripDeleted={handleTripDeleted}
        onSelectTrip={(id) => {
          void loadTrip(id).catch((err) => {
            setError(
              err instanceof ApiError ? err.message : 'Could not open that saved trip.'
            );
          });
        }}
      />

      {/* Main Content Area */}
      <main
        id="main-content"
        tabIndex={-1}
        aria-label="Trip planner"
        aria-busy={isProcessing}
        className={`flex-1 max-w-7xl mx-auto w-full px-4 sm:px-6 lg:px-8 transition-all duration-500 scroll-mt-24 outline-none ${
          hasStarted ? 'py-6 sm:py-8 pb-36' : 'flex flex-col items-center justify-center min-h-[calc(100vh-5rem)] py-12'
        }`}
      >

        {/* ==================================================================== */}
        {/* SCENARIO A: INITIAL CENTERED HERO & INPUT (Clean, like ChatGPT/Perplexity) */}
        {/* ==================================================================== */}
        {!hasStarted ? (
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
                    placeholder="Where do you want to go? e.g., Plan a 7-day Japan trip in spring for two, mid-range budget, food, temples, and train travel..."
                    aria-label="Describe your trip"
                    className="w-full resize-none bg-transparent pr-12 text-sm leading-relaxed text-ink placeholder:text-muted focus:outline-none sm:text-base"
                  />
                </div>

                <div className="mt-2 flex items-center justify-between border-t border-line pt-3">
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

                  <button
                    type="submit"
                    disabled={!hasPlanningInput || isProcessing}
                    className="ml-auto inline-flex items-center gap-2 rounded-xl bg-terracotta px-6 py-2.5 text-xs font-semibold text-cream shadow-lg shadow-terracotta/20 transition-all duration-200 hover:bg-[#8F371A] disabled:cursor-not-allowed disabled:bg-transparent disabled:text-muted disabled:shadow-none disabled:ring-1 disabled:ring-inset disabled:ring-line sm:text-sm"
                  >
                    {isProcessing ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        <span>Planning Trip...</span>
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
                  disabled={isProcessing}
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

                return (
                  <AssistantMessageCard
                    key={message.id}
                    content={message.content}
                    data={message.data}
                    query={precedingUserQuery}
                    baseQuery={initialQuery}
                    timestamp={message.timestamp}
                    onOpenSpecs={() => setIsTechSpecsOpen(true)}
                    onSelectPrompt={(prompt) => handlePlanTrip(prompt)}
                  />
                );
              })}

              {/* Live Planning Radar while generating */}
              {isProcessing && (
                <div className="animate-in fade-in duration-300">
                  <PlanningRadar
                    tasks={tasks}
                    isProcessing={isProcessing}
                  />
                </div>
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
                      onClick={() => {
                        const lastUserMsg = [...messages].reverse().find(m => m.role === 'user');
                        if (lastUserMsg) handlePlanTrip(lastUserMsg.content, true);
                      }}
                      className="mt-3 inline-flex items-center gap-1.5 rounded-full border border-terracotta/30 bg-terracotta/10 px-3 py-1.5 text-xs font-semibold text-terracotta transition hover:bg-terracotta/15"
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

      {/* ==================================================================== */}
      {/* FLOATING BOTTOM CHAT DOCK (Always available when conversation is active) */}
      {/* ==================================================================== */}
      {hasStarted && (
        <div className="fixed bottom-4 sm:bottom-6 left-1/2 -translate-x-1/2 w-full max-w-3xl px-4 z-40 animate-in slide-in-from-bottom-6 duration-300">
          <form
            onSubmit={(e) => { e.preventDefault(); handlePlanTrip(); }}
            className="flex items-center gap-2 rounded-full border border-line bg-cream p-2 shadow-paper transition focus-within:ring-2 focus-within:ring-terracotta/20 sm:p-2.5"
          >
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={handleKeyDown}
              disabled={isProcessing}
              placeholder={isProcessing ? "Searching live travel information..." : "Ask a follow-up question... e.g. 'Add a day trip to Nara on Day 4' or 'Switch to boutique stays under $200/night'"}
              aria-label="Ask a follow-up question"
              className="flex-1 bg-transparent px-3 py-1.5 text-xs text-ink placeholder:text-muted focus:outline-none sm:text-sm"
            />

            <button
              type="submit"
              disabled={!query.trim() || isProcessing}
              aria-label={isProcessing ? 'Planning your trip' : 'Send message'}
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
      {!hasStarted && (
        <footer className="border-t border-line bg-paper/80 py-6 text-center text-xs text-muted">
          <div className="mx-auto max-w-7xl space-y-1.5 px-4 sm:px-6 lg:px-8">
            <div className="flex flex-col items-center gap-1 text-xs font-medium text-muted sm:flex-row sm:gap-4">
              <span className="font-display text-sm font-semibold text-ink">Roamly</span>
              <span aria-hidden="true" className="hidden sm:inline">·</span>
              <button
                type="button"
                onClick={() => setIsTechSpecsOpen(true)}
                className="rounded py-1 text-terracotta transition hover:text-[#8F371A]"
              >
                System Specs & Architecture
              </button>
              <span aria-hidden="true" className="hidden sm:inline">·</span>
              <a
                href="/architecture.html"
                target="_blank"
                rel="noopener noreferrer"
                className="rounded py-1 text-muted transition hover:text-ink"
              >
                DAG Topology
                <span className="sr-only"> (opens in a new tab)</span>
              </a>
            </div>
            <p className="text-[11px] text-muted">
              Travel, thoughtfully planned. Trains, road trips, and long weekends.
            </p>
            <p className="font-mono text-[10px] tracking-wide text-muted">
              LangGraph · FastMCP · DeepSeek → Gemini
            </p>
          </div>
        </footer>
      )}

    </div>
  );
};

export default App;

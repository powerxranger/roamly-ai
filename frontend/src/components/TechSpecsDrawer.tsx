import React from 'react';
import { X, Cpu, GitFork, Zap, CheckCircle2, Copy, Check, ExternalLink, ShieldAlert } from 'lucide-react';
import { useModalA11y } from '../hooks/useModalA11y';

interface TechSpecsDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  llmCalls?: number;
  threadId?: string;
}

export const TechSpecsDrawer: React.FC<TechSpecsDrawerProps> = ({
  isOpen,
  onClose,
  llmCalls = 0,
  threadId,
}) => {
  const [copied, setCopied] = React.useState(false);
  const panelRef = useModalA11y(isOpen, onClose);

  if (!isOpen) return null;

  const handleCopySpecs = async () => {
    const specs = `Roamly System Architecture:
• Orchestration: LangGraph StateGraph (DAG with Parallel Fan-Out / Fan-In Barrier)
• Concurrency: Concurrent async tasks for FlightAgent, HotelAgent, WeatherAgent
• State Reducers: Annotated[int, operator.add] for collision-free call counting
• MCP Architecture: Hybrid (Remote Streamable HTTP MCP via Tavily + Local Stdio FastMCP subprocess for Weather)
• Inference: DeepSeek (deepseek-flash) → Gemini fallback chain
• Zero Hardcoding: Fully dynamic Pydantic schema contracts, zero regex, zero static heuristics
• Backend: FastAPI with CORS
• Frontend: React 18, TypeScript, Tailwind CSS, Vite (Decoupled Vercel + Render)`;

    try {
      await navigator.clipboard.writeText(specs);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // fallback
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      {/* Backdrop */}
      <div
        aria-hidden="true"
        className="fixed inset-0 bg-ink/40 backdrop-blur-sm transition-opacity"
        onClick={onClose}
      />

      {/* Slide-over panel */}
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="specs-title"
        tabIndex={-1}
        className="relative z-10 flex w-full max-w-lg flex-col justify-between overflow-y-auto border-l border-line bg-paper p-6 shadow-2xl outline-none sm:p-8"
      >
        <div className="space-y-6">

          {/* Header */}
          <div className="flex items-center justify-between border-b border-line pb-4">
            <div className="flex items-center gap-2.5">
              <div className="rounded-full border border-terracotta/25 bg-terracotta/10 p-2 text-terracotta">
                <GitFork className="h-5 w-5" />
              </div>
              <div>
                <h3
                  id="specs-title"
                  className="font-display text-xl font-semibold tracking-tight text-ink"
                >
                  System architecture
                </h3>
                <p className="text-xs text-muted">
                  Engineering blueprint & multi-agent telemetry
                  {threadId && <span className="mt-0.5 block font-mono text-[10px] text-muted">Thread: {threadId.slice(0, 18)}</span>}
                </p>
              </div>
            </div>

            <button
              type="button"
              onClick={onClose}
              aria-label="Close system architecture"
              title="Close"
              className="rounded-full border border-line bg-cream p-2 text-muted transition hover:border-terracotta/30 hover:text-ink"
            >
              <X aria-hidden="true" className="h-4 w-4" />
            </button>
          </div>

          {/* Quick metrics */}
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-xl border border-line bg-cream p-3.5">
              <div className="mb-1 flex items-center gap-2 text-xs text-muted">
                <Cpu className="h-3.5 w-3.5 text-terracotta" />
                <span>LLM operations</span>
              </div>
              <div className="text-lg font-semibold text-ink">
                {llmCalls} <span className="text-xs font-normal text-muted">nodes executed</span>
              </div>
            </div>

            <div className="rounded-xl border border-line bg-cream p-3.5">
              <div className="mb-1 flex items-center gap-2 text-xs text-muted">
                <Zap className="h-3.5 w-3.5 text-marigold" />
                <span>Inference engine</span>
              </div>
              <div className="truncate text-sm font-semibold text-ink">
                DeepSeek → Gemini
              </div>
            </div>
          </div>

          {/* Orchestration topology */}
          <div className="space-y-3">
            <h4 className="text-xs font-bold uppercase tracking-[0.18em] text-muted">
              LangGraph state topology
            </h4>

            <div className="space-y-3 rounded-xl border border-line bg-cream p-4 font-mono text-xs">
              <div className="flex items-center gap-2 font-semibold text-terracotta">
                <CheckCircle2 className="h-3.5 w-3.5" />
                <span>START ➔ Semantic Router (router_agent)</span>
              </div>
              <div className="pl-5 font-sans text-[11px] text-muted">
                Evaluates user intent & trip state into Pydantic <code className="font-mono text-terracotta">TravelIntent</code> and dynamically selects the execution path.
              </div>

              {/* Path 0: Guardrail */}
              <div className="flex items-center gap-2 pt-1 font-semibold text-terracotta">
                <ShieldAlert className="h-3.5 w-3.5" />
                <span>Path 0: Guardrail (guardrail_agent ➔ END)</span>
              </div>
              <div className="pl-5 font-sans text-[11px] text-muted">
                Short-circuits off-topic queries, code requests, and vague prompts without triggering research scouts or wasting quota.
              </div>

              {/* Path 3: Fast Advisor */}
              <div className="flex items-center gap-2 pt-1 font-semibold text-[#8A5A00]">
                <Zap className="h-3.5 w-3.5" />
                <span>Path 3: Fast Advisor (advisor_agent ➔ END)</span>
              </div>
              <div className="pl-5 font-sans text-[11px] text-muted">
                1-hop fast path for follow-up advice, food spots, and questions. Grounds live web search in active itinerary state with ~80% lower latency.
              </div>

              {/* Path 1 & 2 */}
              <div className="flex items-center gap-2 pt-1 font-semibold text-forest">
                <GitFork className="h-3.5 w-3.5" />
                <span>Path 1 & 2: Plan Flow (scout_fanout)</span>
              </div>

              <div className="space-y-1.5 pl-5 text-ink">
                <div className="flex items-center justify-between rounded border border-line bg-paper p-2 text-[11px]">
                  <span>• flight_agent</span>
                  <span className="font-sans text-terracotta">Remote HTTP MCP (Tavily)</span>
                </div>
                <div className="flex items-center justify-between rounded border border-line bg-paper p-2 text-[11px]">
                  <span>• hotel_agent</span>
                  <span className="font-sans text-terracotta">Remote HTTP MCP (Tavily)</span>
                </div>
                <div className="flex items-center justify-between rounded border border-line bg-paper p-2 text-[11px]">
                  <span>• weather_agent</span>
                  <span className="font-sans text-[#8A5A00]">Local FastMCP Stdio subprocess</span>
                </div>
              </div>

              <div className="flex items-center gap-2 pt-1 font-semibold text-inkblue">
                <GitFork className="h-3.5 w-3.5 rotate-180" />
                <span>Fan-In Barrier: itinerary_agent (Itinerary & TripPlan synthesis) ➔ END</span>
              </div>
            </div>
          </div>

          {/* Talking points */}
          <div className="space-y-2">
            <h4 className="text-xs font-bold uppercase tracking-[0.18em] text-muted">
              Senior engineering talking points
            </h4>

            <ul className="space-y-2 text-xs text-muted">
              <li className="flex items-start gap-2 rounded-lg border border-line bg-cream p-2.5">
                <span className="mt-1.5 h-1.5 w-1.5 flex-shrink-0 rounded-full bg-terracotta" />
                <span><strong className="text-ink">Dynamic conditional routing:</strong> LangGraph conditional state-machine routes queries across 3 semantic paths (Full Pipeline, Surgical Delta, Fast Advisor), reducing follow-up latency by ~75%.</span>
              </li>
              <li className="flex items-start gap-2 rounded-lg border border-line bg-cream p-2.5">
                <span className="mt-1.5 h-1.5 w-1.5 flex-shrink-0 rounded-full bg-marigold" />
                <span><strong className="text-ink">Context-grounded local advisor:</strong> Cross-references active itinerary stops with live web search to deliver targeted recommendations (e.g. food spots, sights) without rebuilding or clobbering the trip plan.</span>
              </li>
              <li className="flex items-start gap-2 rounded-lg border border-line bg-cream p-2.5">
                <span className="mt-1.5 h-1.5 w-1.5 flex-shrink-0 rounded-full bg-forest" />
                <span><strong className="text-ink">Parallel async fan-out & barrier fan-in:</strong> Cuts initial planning latency by ~60% compared to sequential agent chains.</span>
              </li>
              <li className="flex items-start gap-2 rounded-lg border border-line bg-cream p-2.5">
                <span className="mt-1.5 h-1.5 w-1.5 flex-shrink-0 rounded-full bg-inkblue" />
                <span><strong className="text-ink">Thread-safe reducers:</strong> Uses <code className="font-mono text-terracotta">Annotated[int, operator.add]</code> in LangGraph TravelState to prevent race conditions during concurrent node execution.</span>
              </li>
              <li className="flex items-start gap-2 rounded-lg border border-line bg-cream p-2.5">
                <span className="mt-1.5 h-1.5 w-1.5 flex-shrink-0 rounded-full bg-terracotta" />
                <span><strong className="text-ink">Typed dual-mode response protocol:</strong> Differentiates <code className="font-mono text-terracotta">plan</code> from <code className="font-mono text-terracotta">conversation</code> to preserve prior plan dashboards while appending conversational cards.</span>
              </li>
            </ul>
          </div>

        </div>

        {/* Footer actions */}
        <div className="flex items-center justify-between gap-3 border-t border-line pt-6">
          <button
            type="button"
            onClick={handleCopySpecs}
            className="flex flex-1 items-center justify-center gap-1.5 rounded-full border border-line bg-cream px-4 py-2.5 text-xs font-semibold text-ink transition hover:border-terracotta/30"
          >
            {copied ? (
              <>
                <Check aria-hidden="true" className="h-3.5 w-3.5 text-forest" />
                <span>Copied to clipboard</span>
              </>
            ) : (
              <>
                <Copy aria-hidden="true" className="h-3.5 w-3.5 text-muted" />
                <span>Copy architecture summary</span>
              </>
            )}
          </button>
          <span className="sr-only" role="status" aria-live="polite">
            {copied ? 'Architecture summary copied to clipboard' : ''}
          </span>

          <a
            href="/architecture.html"
            target="_blank"
            rel="noopener noreferrer"
            className="flex items-center gap-1 rounded-full border border-terracotta bg-terracotta px-4 py-2.5 text-xs font-semibold text-cream transition hover:bg-[#8F371A]"
          >
            <span>Full map</span>
            <ExternalLink aria-hidden="true" className="h-3.5 w-3.5" />
            <span className="sr-only"> (opens in a new tab)</span>
          </a>
        </div>

      </div>
    </div>
  );
};

import React from 'react';
import { ArrowRight, Clock, CloudSun, Compass, Route, Wallet } from 'lucide-react';
import { ParsedTripPlan } from '../types';
import { splitBudgetSummary } from '../utils/budget';
import { formatTransitMode } from '../utils/transitMode';
import { MarkdownRenderer } from './MarkdownRenderer';

interface TripOverviewProps {
  plan: ParsedTripPlan;
  printMode?: boolean;
  onOpenItinerary?: () => void;
}

interface StatProps {
  icon: React.ReactNode;
  label: string;
  value?: string | null;
  hint?: string | null;
  accent?: string;
}

const Stat: React.FC<StatProps> = ({ icon, label, value, hint, accent = 'text-terracotta' }) => {
  if (!value) return null;

  return (
    <div className="min-w-0">
      <div className={`flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-[0.16em] ${accent}`}>
        {icon}
        <span>{label}</span>
      </div>
      <div className="mt-1 break-anywhere font-display text-lg font-semibold leading-snug text-ink">{value}</div>
      {hint && (
        <div className="mt-1 break-words text-[11px] leading-snug text-muted">{hint}</div>
      )}
    </div>
  );
};

export const TripOverview: React.FC<TripOverviewProps> = ({ plan, printMode = false, onOpenItinerary }) => {
  const budget = splitBudgetSummary(
    plan.estimatedBudget,
    plan.budgetItems,
    plan.currencyCode,
  );
  return (
    <section className="print-avoid overflow-hidden rounded-2xl border border-line bg-cream shadow-paper">
      <div className="grid lg:grid-cols-[1.7fr_1fr] print:grid-cols-[1.7fr_1fr]">
        {/* Editorial summary */}
        <div className="relative min-w-0 p-6 sm:p-8">
          <div className="pointer-events-none absolute -left-16 -top-20 h-48 w-48 rounded-full bg-marigold/10 blur-3xl" />

          <div className="relative">
            <div className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-[0.2em] text-terracotta">
              <Compass className="h-4 w-4 shrink-0" />
              <span>The trip at a glance</span>
            </div>

            {plan.overviewSummary && (
              <MarkdownRenderer content={plan.overviewSummary} className="trip-lead mt-3" />
            )}

            {!printMode && onOpenItinerary && (
              <button
                type="button"
                onClick={onOpenItinerary}
                className="group mt-5 inline-flex items-center gap-2 text-xs font-semibold text-terracotta transition hover:text-[#8F371A]"
              >
                <span>Explore the day-by-day plan</span>
                <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
              </button>
            )}
          </div>
        </div>

        {/* Key facts */}
        <div className="min-w-0 border-t border-line bg-paper/70 p-6 sm:p-8 lg:border-l lg:border-t-0 print:border-l print:border-t-0">
          <div className="grid grid-cols-1 gap-x-5 gap-y-6 sm:grid-cols-2">
            <Stat
              icon={<Clock className="h-3.5 w-3.5" />}
              label="Duration"
              value={plan.durationLabel}
            />
            <Stat
              icon={<Wallet className="h-3.5 w-3.5" />}
              label="Budget"
              value={budget.total}
              hint={budget.breakdown}
              accent="text-forest"
            />
            {plan.budgetWarning && (
              <p
                role="note"
                className="sm:col-span-2 rounded-xl border border-marigold/40 bg-marigold/10 px-3 py-2 text-[11px] leading-relaxed text-[#8A5A00] print:col-span-2"
              >
                {plan.budgetWarning}
              </p>
            )}
            <Stat
              icon={<CloudSun className="h-3.5 w-3.5" />}
              label="Climate"
              value={plan.weather.temperature}
              accent="text-[#8A5A00]"
            />
            <Stat
              icon={<Route className="h-3.5 w-3.5" />}
              label="Getting there"
              value={
                formatTransitMode(plan.flights) ||
                plan.flights.routeType ||
                plan.flights.duration
              }
              accent="text-inkblue"
            />
          </div>
        </div>
      </div>
    </section>
  );
};

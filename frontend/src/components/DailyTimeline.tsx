import React, { useState } from 'react';
import {
  Sun,
  Sunrise,
  Moon,
  Calendar,
  Compass,
  ChevronDown,
  ChevronUp
} from 'lucide-react';
import { ParsedItineraryDay } from '../types';
import { InlineMarkdown, MarkdownRenderer } from './MarkdownRenderer';

interface DailyTimelineProps {
  days: ParsedItineraryDay[];
  rawText?: string;
}

export const DailyTimeline: React.FC<DailyTimelineProps> = ({ days, rawText }) => {
  const [selectedDay, setSelectedDay] = useState<number>(days[0]?.dayNumber || 1);
  const [showRaw, setShowRaw] = useState(false);

  const activeDayData = days.find(d => d.dayNumber === selectedDay) || days[0];

  const slotCount = [
    Boolean(activeDayData?.morning),
    Boolean(activeDayData?.afternoon),
    Boolean(activeDayData?.evening),
  ].filter(Boolean).length;
  const slotGridClass =
    slotCount >= 3 ? 'md:grid-cols-3' : slotCount === 2 ? 'md:grid-cols-2' : 'md:grid-cols-1';

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0">
          <span className="text-[11px] font-bold uppercase tracking-[0.18em] text-terracotta">
            Day-by-day journey
          </span>
          <h3 className="font-display text-2xl font-semibold tracking-tight text-ink">
            Daily itinerary
          </h3>
        </div>

        {rawText?.trim() && (
          <button
            type="button"
            onClick={() => setShowRaw(!showRaw)}
            aria-expanded={showRaw}
            aria-controls="full-schedule"
            className="flex shrink-0 items-center gap-1 rounded-full border border-line bg-cream px-3 py-1.5 text-xs text-muted transition hover:border-terracotta/30 hover:text-ink"
          >
            <span>{showRaw ? 'Hide raw schedule' : 'View full schedule'}</span>
            {showRaw ? (
              <ChevronUp aria-hidden="true" className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown aria-hidden="true" className="h-3.5 w-3.5" />
            )}
          </button>
        )}
      </div>

      {days.length > 1 && (
        <div className="flex items-center gap-2 overflow-x-auto pb-2 scrollbar-none">
          {days.map((day) => {
            const isSelected = day.dayNumber === selectedDay;
            return (
              <button
                key={day.dayNumber}
                type="button"
                onClick={() => setSelectedDay(day.dayNumber)}
                aria-pressed={isSelected}
                aria-label={`Day ${day.dayNumber}: ${day.title}`}
                title={day.title}
                className={`flex flex-shrink-0 items-center gap-2 rounded-full border px-4 py-2.5 text-xs font-semibold transition-all duration-200 ${
                  isSelected
                    ? 'border-terracotta bg-terracotta text-cream shadow-paper'
                    : 'border-line bg-cream text-muted hover:border-terracotta/30 hover:text-ink'
                }`}
              >
                <Calendar aria-hidden="true" className="h-3.5 w-3.5" />
                <span>Day {day.dayNumber}</span>
              </button>
            );
          })}
        </div>
      )}

      {!activeDayData && (
        <div className="rounded-2xl border border-dashed border-line bg-cream p-8 text-center">
          <p className="text-sm text-muted">
            The day-by-day plan isn&apos;t available for this trip yet.
          </p>
        </div>
      )}

      {activeDayData && (
        <div className="relative overflow-hidden rounded-2xl border border-line bg-cream p-6 shadow-paper sm:p-8">
          <div className="pointer-events-none absolute -right-10 -top-10 h-40 w-40 rounded-full bg-marigold/10 blur-3xl" />

          <div className="border-b border-line pb-6">
            <div className="mb-1 flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
              <span>Day {activeDayData.dayNumber} schedule</span>
            </div>
            <h4 className="break-words font-display text-2xl font-semibold tracking-tight text-ink">
              {activeDayData.title}
            </h4>

            {activeDayData.highlights && activeDayData.highlights.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-2">
                {activeDayData.highlights.map((h, i) => (
                  <span
                    key={i}
                    className="inline-flex max-w-full items-start gap-1.5 rounded-lg border border-terracotta/20 bg-terracotta/5 px-3 py-1.5 text-xs font-medium leading-snug text-terracotta"
                  >
                    <Compass className="mt-0.5 h-3 w-3 shrink-0 text-terracotta" />
                    <span className="break-anywhere">{h}</span>
                  </span>
                ))}
              </div>
            )}
          </div>

          {slotCount > 0 && (
            <div className={`grid grid-cols-1 gap-4 pt-6 ${slotGridClass}`}>
              {activeDayData.morning && (
              <div className="flex min-w-0 flex-col rounded-xl border border-line bg-paper p-5">
                <div>
                  <div className="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#8A5A00]">
                    <Sunrise className="h-4 w-4 shrink-0" />
                    <span>Morning</span>
                  </div>
                  <p className="break-anywhere text-xs leading-relaxed text-ink/90 sm:text-sm">
                    <InlineMarkdown content={activeDayData.morning} />
                  </p>
                </div>
              </div>
            )}

            {activeDayData.afternoon && (
              <div className="flex min-w-0 flex-col rounded-xl border border-line bg-paper p-5">
                <div>
                  <div className="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-terracotta">
                    <Sun className="h-4 w-4 shrink-0" />
                    <span>Afternoon</span>
                  </div>
                  <p className="break-anywhere text-xs leading-relaxed text-ink/90 sm:text-sm">
                    <InlineMarkdown content={activeDayData.afternoon} />
                  </p>
                </div>
              </div>
            )}

            {activeDayData.evening && (
              <div className="flex min-w-0 flex-col rounded-xl border border-line bg-paper p-5">
                <div>
                  <div className="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-inkblue">
                    <Moon className="h-4 w-4 shrink-0" />
                    <span>Evening & dinner</span>
                  </div>
                  <p className="break-anywhere text-xs leading-relaxed text-ink/90 sm:text-sm">
                    <InlineMarkdown content={activeDayData.evening} />
                  </p>
                </div>
              </div>
            )}
            </div>
          )}

          {(!activeDayData.morning && !activeDayData.afternoon && !activeDayData.evening) && (
            <div className="mt-6 rounded-xl border border-line bg-paper p-4">
              <MarkdownRenderer content={activeDayData.rawText} compact />
            </div>
          )}
        </div>
      )}

      {rawText?.trim() && (
        <div
          id="full-schedule"
          hidden={!showRaw}
          className="rounded-2xl border border-line bg-paper p-6"
        >
          <MarkdownRenderer content={rawText} />
        </div>
      )}
    </div>
  );
};

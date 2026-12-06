import React from 'react';
import { ArrowRight, Compass, GitFork } from 'lucide-react';
import { TravelSuccessResponse } from '../types';
import { ResultsViewer } from './ResultsViewer';
import { MarkdownRenderer } from './MarkdownRenderer';

/** Traveler-facing label for the work that produced this reply. */
function describeRun(data: TravelSuccessResponse): string {
  if (data.response_type !== 'conversation') {
    return `${data.llm_calls} AI ${data.llm_calls === 1 ? 'step' : 'steps'}`;
  }
  return data.llm_calls <= 1 ? 'Quick reply' : 'Travel advice';
}

interface AssistantMessageCardProps {
  content: string;
  data?: TravelSuccessResponse;
  query: string;
  baseQuery: string;
  timestamp: Date;
  onOpenSpecs: () => void;
  onSelectPrompt?: (prompt: string) => void;
}

export const AssistantMessageCard: React.FC<AssistantMessageCardProps> = ({
  content,
  data,
  query,
  baseQuery,
  timestamp,
  onOpenSpecs,
  onSelectPrompt,
}) => {
  const formattedTime = timestamp.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
  });

  return (
    <div className="w-full space-y-4">
      {/* Assistant header */}
      <div className="flex items-center justify-between px-2">
        <div className="flex items-center gap-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-full border border-terracotta/25 bg-terracotta/10 text-terracotta">
            <Compass className="h-3.5 w-3.5" />
          </div>
          <span className="font-display text-sm font-semibold text-ink">Roamly</span>
          <span className="text-xs text-muted/50">•</span>
          <span className="font-mono text-[11px] text-muted">{formattedTime}</span>
        </div>

        {data && (
          <button
            type="button"
            onClick={onOpenSpecs}
            className="inline-flex items-center gap-1.5 rounded-full border border-line bg-cream px-2.5 py-1 text-[11px] text-muted transition hover:border-terracotta/30 hover:text-ink"
            title="See how this reply was made"
          >
            <GitFork className="h-3 w-3 text-terracotta" />
            <span>{describeRun(data)}</span>
          </button>
        )}
      </div>

      {/* Structured plan or conversational markdown */}
      {data && data.response_type !== 'conversation' && data.plan ? (
        <ResultsViewer
          data={data}
          query={query}
          baseQuery={baseQuery}
          onSelectPrompt={onSelectPrompt}
        />
      ) : (
        <div className="space-y-3">
          <div className="rounded-2xl border border-line bg-cream p-6 shadow-paper sm:p-7">
            <MarkdownRenderer content={content} />
          </div>

          {data?.followup_suggestions && data.followup_suggestions.length > 0 && (
            <div className="space-y-2.5 rounded-2xl border border-line bg-cream/70 p-4 shadow-paper sm:p-5">
              <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.18em] text-terracotta">
                <Compass className="h-3.5 w-3.5" />
                <span>Suggested next stops</span>
              </div>
              <div className="flex flex-wrap gap-2 pt-0.5">
                {data.followup_suggestions.map((suggestion, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => onSelectPrompt?.(suggestion)}
                    className="group flex cursor-pointer items-center gap-2 rounded-full border border-terracotta/20 bg-terracotta/5 px-3.5 py-2 text-left text-xs font-medium text-ink transition-all hover:border-terracotta/40 hover:text-terracotta"
                  >
                    <span>{suggestion}</span>
                    <ArrowRight className="h-3 w-3 text-terracotta opacity-60 transition-all group-hover:translate-x-0.5 group-hover:opacity-100" />
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

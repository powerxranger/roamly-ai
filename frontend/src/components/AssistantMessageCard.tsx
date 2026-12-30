import React from 'react';
import { ArrowRight, Compass, Sparkles } from 'lucide-react';
import { MessageImageAssignment, TravelSuccessResponse } from '../types';
import { useDestinationImageState } from '../hooks/useDestinationImage';
import { ResultsViewer } from './ResultsViewer';
import { MarkdownRenderer } from './MarkdownRenderer';
import { PlaceImage } from './PlaceImage';

interface AssistantMessageCardProps {
  content: string;
  data?: TravelSuccessResponse;
  query: string;
  baseQuery: string;
  timestamp: Date;
  onSelectPrompt?: (prompt: string) => void;
  onPrint?: () => void;
  image?: MessageImageAssignment;
}

export const AssistantMessageCard: React.FC<AssistantMessageCardProps> = ({
  content,
  data,
  query,
  baseQuery,
  timestamp,
  onSelectPrompt,
  onPrint,
  image,
}) => {
  const formattedTime = timestamp.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
  });
  const { image: resolvedImage, loading: imageLoading } = useDestinationImageState(
    image?.subject
  );
  const heroImage = image?.placement === 'hero' ? resolvedImage : null;
  const heroImageLoading = image?.placement === 'hero' && imageLoading;
  const inlineImage = image?.placement === 'inline' ? resolvedImage : null;
  const inlineImageLoading = image?.placement === 'inline' && imageLoading;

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
      </div>

      {/* Structured plan or conversational markdown */}
      {data && data.response_type !== 'conversation' && data.plan ? (
        <div className="space-y-4">
          {inlineImage ? (
            <div className="space-y-2">
              <div className="flex items-center gap-1.5 px-1 text-[11px] font-bold uppercase tracking-[0.18em] text-terracotta">
                <Sparkles className="h-3.5 w-3.5" />
                <span>New in this update</span>
              </div>
              <PlaceImage
                image={inlineImage}
                className="mx-auto aspect-[16/9] w-full max-w-2xl rounded-2xl border border-line shadow-paper"
              />
            </div>
          ) : inlineImageLoading ? (
            <div className="space-y-2">
              <div className="flex items-center gap-1.5 px-1 text-[11px] font-bold uppercase tracking-[0.18em] text-terracotta">
                <Sparkles className="h-3.5 w-3.5" />
                <span>New in this update</span>
              </div>
              <div
                aria-hidden="true"
                className="mx-auto aspect-[16/9] w-full max-w-2xl animate-pulse rounded-2xl border border-line bg-paper shadow-paper"
              />
            </div>
          ) : null}

          <ResultsViewer
            data={data}
            query={query}
            baseQuery={baseQuery}
            onSelectPrompt={onSelectPrompt}
            onPrint={onPrint}
            heroImage={heroImage}
            heroImageLoading={heroImageLoading}
            tabsStickyClassName="top-24"
          />
        </div>
      ) : (
        <div className="space-y-3">
          <div className="rounded-2xl border border-line bg-cream p-6 shadow-paper sm:p-7">
            <MarkdownRenderer content={content} />
          </div>

          {inlineImage && (
            <PlaceImage
              image={inlineImage}
              className="mx-auto aspect-[16/9] w-full max-w-2xl rounded-2xl border border-line shadow-paper"
            />
          )}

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
                    className="group flex cursor-pointer items-start gap-2 rounded-xl border border-terracotta/20 bg-terracotta/5 px-3.5 py-2 text-left text-xs font-medium text-ink transition-all hover:border-terracotta/40 hover:text-terracotta"
                  >
                    <span className="break-anywhere">{suggestion}</span>
                    <ArrowRight className="mt-0.5 h-3 w-3 shrink-0 text-terracotta opacity-60 transition-all group-hover:translate-x-0.5 group-hover:opacity-100" />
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

import React, { useState } from 'react';
import {
  Clock,
  Wallet,
  CloudSun,
  Copy,
  Check,
  Printer,
  Share2
} from 'lucide-react';
import { ParsedTripPlan, TravelSuccessResponse } from '../types';
import { MarkdownRenderer } from './MarkdownRenderer';

interface TripHeaderProps {
  plan: ParsedTripPlan;
  rawResponse: TravelSuccessResponse;
  onShare?: () => Promise<string>;
  showCopy?: boolean;
}

export const TripHeader: React.FC<TripHeaderProps> = ({
  plan,
  rawResponse,
  onShare,
  showCopy = true,
}) => {
  const [copied, setCopied] = useState(false);
  const [shareStatus, setShareStatus] = useState<'idle' | 'copying' | 'copied' | 'error'>('idle');

  // Local trips can report the destination as the origin (e.g. "Tokyo (Local)").
  // Avoid rendering "Tokyo to Tokyo" in the hero.
  const originLabel = (plan.origin || '').replace(/\s*\(local\)\s*$/i, '').trim();
  const destinationLabel = plan.destinationTitle.trim();
  const showOrigin =
    Boolean(originLabel) &&
    originLabel.toLowerCase() !== destinationLabel.toLowerCase() &&
    !destinationLabel.toLowerCase().startsWith(`${originLabel.toLowerCase()} to `);
  const heroTitle = showOrigin ? `${originLabel} to ${destinationLabel}` : destinationLabel;

  const buildPlanText = () =>
    `# Travel Plan: ${plan.destinationTitle}\n\n` +
    `**Duration**: ${plan.durationLabel}\n` +
    (plan.estimatedBudget ? `**Estimated Budget**: ${plan.estimatedBudget}\n\n` : '\n') +
    `## Overview\n${rawResponse.answer}\n\n` +
    `## Day-by-Day Itinerary\n${rawResponse.itinerary}\n\n` +
    `## Flights\n${rawResponse.flight_results}\n\n` +
    `## Accommodations\n${rawResponse.hotel_results}\n\n` +
    `## Weather & Advice\n${rawResponse.weather_results}\n\n` +
    `---\nCreated by Roamly`;

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(buildPlanText());
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // fallback
    }
  };

  const handlePrint = () => {
    const previousTitle = document.title;
    document.title = `${plan.destinationTitle} — Roamly itinerary`;

    const restoreTitle = () => {
      document.title = previousTitle;
      window.removeEventListener('afterprint', restoreTitle);
    };

    window.addEventListener('afterprint', restoreTitle);
    window.print();
    // Safari sometimes skips afterprint; restore the title regardless.
    window.setTimeout(restoreTitle, 1500);
  };

  const handleShare = async () => {
    if (!onShare || shareStatus === 'copying') return;

    setShareStatus('copying');
    try {
      const url = await onShare();
      try {
        await navigator.clipboard.writeText(url);
      } catch {
        window.prompt('Copy this share link', url);
      }
      setShareStatus('copied');
      window.setTimeout(() => setShareStatus('idle'), 2500);
    } catch {
      setShareStatus('error');
      window.setTimeout(() => setShareStatus('idle'), 2500);
    }
  };

  return (
    <div className="relative w-full overflow-hidden rounded-2xl border border-line bg-gradient-to-br from-cream to-paper p-6 shadow-paper sm:p-8">
      <div className="pointer-events-none absolute -right-12 -top-12 h-48 w-48 rounded-full bg-marigold/10 blur-3xl" />

      <div className="relative z-10 flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
        {/* Destination & summary */}
        <div className="max-w-2xl space-y-3">
          <h2 className="font-display text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
            {heroTitle}
          </h2>

          {plan.overviewSummary && (
            <MarkdownRenderer
              content={plan.overviewSummary}
              compact
              className="max-w-2xl text-ink/90"
            />
          )}

          <div className="flex flex-wrap items-center gap-2.5 pt-1">
            {plan.durationLabel && (
              <div className="flex items-center gap-1.5 rounded-full border border-line bg-paper px-3 py-1.5 text-xs text-ink">
                <Clock className="h-3.5 w-3.5 text-terracotta" />
                <span>{plan.durationLabel}</span>
              </div>
            )}

            {plan.estimatedBudget && (
              <div className="flex items-center gap-1.5 rounded-full border border-forest/25 bg-forest/10 px-3 py-1.5 text-xs text-forest">
                <Wallet className="h-3.5 w-3.5" />
                <span>{plan.estimatedBudget}</span>
              </div>
            )}

            {plan.weather.temperature && (
              <div className="flex items-center gap-1.5 rounded-full border border-marigold/30 bg-marigold/10 px-3 py-1.5 text-xs text-[#8A5A00]">
                <CloudSun className="h-3.5 w-3.5" />
                <span>{plan.weather.temperature}</span>
              </div>
            )}
          </div>
        </div>

        {/* Actions */}
        <div className="flex w-full flex-row flex-wrap items-center gap-2.5 self-start print:hidden lg:w-auto lg:flex-col lg:items-end">
          {showCopy && (
            <>
              <button
                type="button"
                onClick={handleCopy}
                className="flex flex-1 items-center justify-center gap-2 rounded-full border border-line bg-cream px-4 py-2.5 text-xs font-semibold text-ink transition hover:border-terracotta/30 lg:flex-none"
              >
                {copied ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-forest" />
                    <span className="text-forest">Copied</span>
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5 text-muted" />
                    <span>Copy plan</span>
                  </>
                )}
              </button>
              <span className="sr-only" role="status" aria-live="polite">
                {copied ? 'Trip plan copied to clipboard' : ''}
              </span>
            </>
          )}

          {onShare && (
            <>
              <button
                type="button"
                onClick={handleShare}
                disabled={shareStatus === 'copying'}
                title="Create a public read-only link to this plan"
                className="flex flex-1 items-center justify-center gap-2 rounded-full border border-line bg-cream px-4 py-2.5 text-xs font-semibold text-ink transition hover:border-terracotta/30 disabled:cursor-not-allowed disabled:opacity-60 lg:flex-none"
              >
                <Share2 aria-hidden="true" className="h-3.5 w-3.5 text-terracotta" />
                <span className="whitespace-nowrap">
                  {shareStatus === 'copying'
                    ? 'Sharing...'
                    : shareStatus === 'copied'
                    ? 'Link copied'
                    : shareStatus === 'error'
                    ? 'Try again'
                    : 'Share'}
                </span>
              </button>
              <span className="sr-only" role="status" aria-live="polite">
                {shareStatus === 'copied' ? 'Public share link copied to clipboard' : ''}
              </span>
            </>
          )}

          <button
            type="button"
            onClick={handlePrint}
            title="Choose Save as PDF in the print dialog; enable Background graphics for the full look"
            className="flex flex-1 items-center justify-center gap-2 rounded-full border border-terracotta bg-terracotta px-4 py-2.5 text-xs font-semibold text-cream transition hover:bg-[#8F371A] lg:flex-none"
          >
            <Printer aria-hidden="true" className="h-3.5 w-3.5" />
            <span className="whitespace-nowrap">Save as PDF</span>
          </button>
        </div>
      </div>
    </div>
  );
};

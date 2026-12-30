import React, { useRef, useState } from 'react';
import {
  Check,
  Link2,
  Printer,
  Share2,
  Plane,
  Hotel,
  MapPin,
  ArrowUpRight
} from 'lucide-react';
import { DestinationImage, ParsedTripPlan } from '../types';
import { buildPlanBookingLinks } from '../utils/bookingLinks';
import { copyToClipboard } from '../utils/share';
import { PlaceImage } from './PlaceImage';

interface TripHeaderProps {
  plan: ParsedTripPlan;
  onShare?: () => Promise<string>;
  onPrint?: () => void;
  onManageSharing?: () => void;
  heroImage?: DestinationImage | null;
  heroImageLoading?: boolean;
}

export const TripHeader: React.FC<TripHeaderProps> = ({
  plan,
  onShare,
  onPrint,
  onManageSharing,
  heroImage,
  heroImageLoading = false,
}) => {
  const [shareStatus, setShareStatus] = useState<'idle' | 'copying' | 'copied' | 'error'>('idle');
  const [shareError, setShareError] = useState<string | null>(null);
  const shareResetTimerRef = useRef<number | undefined>(undefined);

  const { flights: flightBookingLinks, stays: stayBookingLinks } = React.useMemo(
    () => buildPlanBookingLinks(plan),
    [plan]
  );
  const primaryFlightLink = flightBookingLinks[0];
  const primaryStayLink = stayBookingLinks[0];

  // Local trips can report the destination as the origin (e.g. "Destination (Local)").
  // Avoid rendering "Destination to Destination" in the hero.
  const originLabel = (plan.origin || '').replace(/\s*\(local\)\s*$/i, '').trim();
  const destinationLabel = plan.destinationTitle.trim();
  const showOrigin =
    Boolean(originLabel) &&
    originLabel.toLowerCase() !== destinationLabel.toLowerCase() &&
    !destinationLabel.toLowerCase().startsWith(`${originLabel.toLowerCase()} to `);
  const titleText = destinationLabel || (showOrigin ? originLabel : 'Your trip');

  const handlePrint = () => {
    const previousTitle = document.title;
    document.title = `${plan.destinationTitle} — Roamly itinerary`;

    const restoreTitle = () => {
      document.title = previousTitle;
      window.removeEventListener('afterprint', restoreTitle);
    };

    window.addEventListener('afterprint', restoreTitle);
    onPrint?.();
    // Let the selected plan render into the print sheet before opening dialog.
    window.setTimeout(() => {
      window.print();
      // Safari sometimes skips afterprint; restore the title regardless.
      window.setTimeout(restoreTitle, 1500);
    }, 0);
  };

  const handleShare = async () => {
    if (!onShare || shareStatus === 'copying') return;

    if (shareResetTimerRef.current) {
      window.clearTimeout(shareResetTimerRef.current);
      shareResetTimerRef.current = undefined;
    }

    // Always show progress + confirmation so a second click clearly re-copies.
    setShareStatus('copying');
    setShareError(null);

    try {
      const url = await onShare();
      const copied = await copyToClipboard(url);
      setShareStatus(copied ? 'copied' : 'error');
      if (!copied) {
        setShareError('Copy was cancelled. Click Share to try again.');
      }
      shareResetTimerRef.current = window.setTimeout(() => {
        shareResetTimerRef.current = undefined;
        setShareStatus('idle');
      }, 2500);
    } catch (err) {
      setShareStatus('error');
      setShareError(
        err instanceof Error && err.message
          ? err.message
          : 'Could not create a share link. Please try again.'
      );
      shareResetTimerRef.current = window.setTimeout(() => {
        shareResetTimerRef.current = undefined;
        setShareStatus('idle');
      }, 2500);
    }
  };

  return (
    <div className="relative w-full overflow-hidden rounded-2xl border border-line bg-gradient-to-br from-cream to-paper p-6 shadow-paper sm:p-8">
      <div className="pointer-events-none absolute -right-12 -top-12 h-48 w-48 rounded-full bg-marigold/10 blur-3xl" />

      {heroImage ? (
        <PlaceImage
          image={heroImage}
          eager
          className="-mx-6 -mt-6 mb-6 h-44 border-b border-line sm:-mx-8 sm:-mt-8 sm:mb-8 sm:h-60"
        />
      ) : heroImageLoading ? (
        <div
          aria-hidden="true"
          className="-mx-6 -mt-6 mb-6 h-44 overflow-hidden border-b border-line bg-paper sm:-mx-8 sm:-mt-8 sm:mb-8 sm:h-60"
        >
          <div className="h-full w-full animate-pulse bg-gradient-to-br from-paper via-cream to-paper" />
        </div>
      ) : null}

      <div className="relative z-10 flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
        {/* Destination */}
        <div className="min-w-0 max-w-3xl space-y-2">
          <div className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-[0.2em] text-terracotta">
            <span className="h-1.5 w-1.5 rounded-full bg-marigold" />
            <span>Your itinerary</span>
          </div>

          <h2 className="break-words font-display text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
            {titleText}
          </h2>

          {(showOrigin || plan.travelDates) && (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-base">
              {showOrigin && (
                <span className="inline-flex items-center gap-1.5 font-semibold text-ink">
                  <MapPin aria-hidden="true" className="h-4 w-4 shrink-0 text-terracotta" />
                  <span className="break-anywhere">From {originLabel}</span>
                </span>
              )}
              {showOrigin && plan.travelDates && (
                <span aria-hidden="true" className="hidden h-1 w-1 rounded-full bg-line sm:block" />
              )}
              {plan.travelDates && (
                <span className="break-anywhere text-muted">{plan.travelDates}</span>
              )}
            </div>
          )}
        </div>

        {/* Actions */}
        <div className="flex w-full flex-wrap items-start gap-2.5 self-start print:hidden sm:max-w-md lg:w-[19rem] lg:max-w-none">
          {primaryFlightLink && (
            <a
              href={primaryFlightLink.url}
              target="_blank"
              rel="noopener noreferrer"
              title={primaryFlightLink.label}
              aria-label={`${primaryFlightLink.label} (opens in a new tab)`}
              className="flex grow basis-[calc(50%-0.3125rem)] items-center justify-center gap-2 rounded-full border border-forest/25 bg-forest/10 px-4 py-2.5 text-xs font-semibold text-forest transition hover:border-forest/40 hover:bg-forest/15"
            >
              <Plane aria-hidden="true" className="h-3.5 w-3.5" />
              <span className="whitespace-nowrap">Find flights</span>
              <ArrowUpRight aria-hidden="true" className="h-3 w-3 opacity-70" />
            </a>
          )}

          {primaryStayLink && (
            <a
              href={primaryStayLink.url}
              target="_blank"
              rel="noopener noreferrer"
              title={primaryStayLink.label}
              aria-label={`${primaryStayLink.label} (opens in a new tab)`}
              className="flex grow basis-[calc(50%-0.3125rem)] items-center justify-center gap-2 rounded-full border border-forest/25 bg-forest/10 px-4 py-2.5 text-xs font-semibold text-forest transition hover:border-forest/40 hover:bg-forest/15"
            >
              <Hotel aria-hidden="true" className="h-3.5 w-3.5" />
              <span className="whitespace-nowrap">Find stays</span>
              <ArrowUpRight aria-hidden="true" className="h-3 w-3 opacity-70" />
            </a>
          )}

          {(onShare || onManageSharing) && (
            <div className="flex grow basis-[calc(50%-0.3125rem)] flex-col gap-1">
              {onShare && (
                <>
                  <button
                    type="button"
                    onClick={handleShare}
                    disabled={shareStatus === 'copying'}
                    title={
                      shareStatus === 'idle' || shareStatus === 'error'
                        ? 'Create or copy a public read-only link to this plan'
                        : 'Working on your share link'
                    }
                    className="flex w-full items-center justify-center gap-2 rounded-full border border-line bg-cream px-4 py-2.5 text-xs font-semibold text-ink transition hover:border-terracotta/30 disabled:cursor-not-allowed disabled:bg-paper disabled:text-muted"
                  >
                    {shareStatus === 'copied' ? (
                      <Check aria-hidden="true" className="h-3.5 w-3.5 text-forest" />
                    ) : (
                      <Share2 aria-hidden="true" className="h-3.5 w-3.5 text-terracotta" />
                    )}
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
                    {shareStatus === 'copied'
                      ? 'Public share link copied to clipboard'
                      : shareError || ''}
                  </span>
                  {shareError && (
                    <p role="alert" className="px-1 text-[11px] leading-snug text-terracotta">
                      {shareError}
                    </p>
                  )}
                </>
              )}

              {onManageSharing && (
                <button
                  type="button"
                  onClick={onManageSharing}
                  title="Copy, open or revoke shared links for this trip"
                  className="flex w-full items-center justify-center gap-1.5 rounded-full px-2 py-1 text-[11px] font-semibold leading-snug text-muted transition hover:text-terracotta"
                >
                  <Link2 aria-hidden="true" className="h-3 w-3 shrink-0" />
                  <span>Manage shared links</span>
                </button>
              )}
            </div>
          )}

          <button
            type="button"
            onClick={handlePrint}
            title="Choose Save as PDF in the print dialog; enable Background graphics for the full look"
            className="flex grow basis-[calc(50%-0.3125rem)] items-center justify-center gap-2 rounded-full border border-terracotta bg-terracotta px-4 py-2.5 text-xs font-semibold text-cream transition hover:bg-[#8F371A]"
          >
            <Printer aria-hidden="true" className="h-3.5 w-3.5" />
            <span className="whitespace-nowrap">Save as PDF</span>
          </button>
        </div>
      </div>
    </div>
  );
};

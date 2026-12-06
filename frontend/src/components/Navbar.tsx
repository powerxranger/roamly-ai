import React from 'react';
import {
  Compass,
  CheckCircle2,
  AlertTriangle,
  ExternalLink,
  GitFork,
  History,
  Laptop,
} from 'lucide-react';

interface NavbarProps {
  isOnline: boolean | null;
  llmCalls?: number | null;
  onOpenSpecs?: () => void;
  onOpenTrips?: () => void;
}

export const Navbar: React.FC<NavbarProps> = ({
  isOnline,
  llmCalls,
  onOpenSpecs,
  onOpenTrips,
}) => {
  return (
    <header className="sticky top-0 z-40 border-b border-line bg-paper print:hidden">
      <div className="mx-auto flex h-20 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">

        {/* Masthead */}
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-full border border-terracotta/30 bg-terracotta/10 text-terracotta">
            <Compass className="h-5 w-5" />
          </div>
          <div>
            <div className="flex items-baseline gap-2">
              <span className="font-display text-2xl font-semibold tracking-tight text-ink">
                Roamly
              </span>
              <span className="hidden text-[10px] font-semibold uppercase tracking-[0.22em] text-terracotta sm:inline">
                Travel journal
              </span>
            </div>
            <p className="text-[11px] text-muted">Travel, thoughtfully planned.</p>
          </div>
        </div>

        {/* Right navigation & status */}
        <div className="flex items-center gap-2 sm:gap-3">
          <span
            title="No account needed. Trips are saved on this device. Clearing browser data or switching devices starts a fresh profile."
            className="hidden items-center gap-1.5 rounded-full border border-line bg-cream px-3 py-1.5 text-xs font-medium text-muted sm:inline-flex"
          >
            <Laptop className="h-3.5 w-3.5 text-muted" />
            <span>This device</span>
          </span>

          {onOpenTrips && (
            <button
              type="button"
              onClick={onOpenTrips}
              aria-label="My Trips"
              className="inline-flex items-center gap-1.5 rounded-full border border-line bg-cream px-3 py-1.5 text-xs font-semibold text-ink transition hover:border-terracotta/40 hover:text-terracotta"
              title="Open your saved trips"
            >
              <History className="h-3.5 w-3.5 text-terracotta" />
              <span className="hidden sm:inline">My Trips</span>
            </button>
          )}

          {onOpenSpecs && (
            <button
              type="button"
              onClick={onOpenSpecs}
              aria-label="System Specs"
              className="hidden items-center gap-1.5 rounded-full border border-transparent px-2.5 py-1.5 text-xs font-medium text-muted transition hover:text-ink md:inline-flex"
              title="Open the system architecture drawer"
            >
              <GitFork className="h-3.5 w-3.5 text-inkblue" />
              <span>System Specs</span>
              {typeof llmCalls === 'number' && llmCalls > 0 && (
                <span className="rounded-full bg-marigold/20 px-1.5 py-0.2 text-[10px] font-semibold text-terracotta">
                  {llmCalls}
                </span>
              )}
            </button>
          )}

          {/* Backend health */}
          <div
            role="status"
            aria-live="polite"
            aria-label={
              isOnline === true
                ? 'Roamly backend online'
                : isOnline === false
                ? 'Roamly backend offline'
                : 'Connecting to Roamly backend'
            }
            className={`flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors ${
              isOnline === true
                ? 'border-forest/25 bg-forest/10 text-forest'
                : isOnline === false
                ? 'border-terracotta/30 bg-terracotta/10 text-terracotta'
                : 'border-marigold/40 bg-marigold/10 text-ink'
            }`}
          >
            {isOnline === true ? (
              <>
                <CheckCircle2 className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Online</span>
              </>
            ) : isOnline === false ? (
              <>
                <AlertTriangle className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Offline</span>
              </>
            ) : (
              <>
                <span className="h-2 w-2 animate-ping rounded-full bg-marigold" />
                <span>Connecting</span>
              </>
            )}
          </div>

          <a
            href="/architecture.html"
            target="_blank"
            rel="noopener noreferrer"
            aria-label="Topology (opens in a new tab)"
            title="Inspect the interactive architecture diagram"
            className="hidden items-center gap-1 rounded-full border border-transparent px-2.5 py-1.5 text-xs text-muted transition hover:border-line hover:text-ink lg:flex"
          >
            <span>Topology</span>
            <ExternalLink className="h-3 w-3" />
          </a>
        </div>

      </div>
    </header>
  );
};

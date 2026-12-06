import React, { useCallback, useEffect, useState } from 'react';
import {
  X,
  History,
  MapPin,
  CalendarDays,
  Wallet,
  Trash2,
  Loader2,
  ArrowRight,
  RefreshCw,
} from 'lucide-react';
import { listTrips, deleteTrip, ApiError } from '../api';
import { TripSummary } from '../types';
import { useModalA11y } from '../hooks/useModalA11y';

interface TripsDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  onSelectTrip: (threadId: string) => void;
  onTripDeleted?: (threadId: string) => void;
}

const formatDate = (iso: string) => {
  if (!iso) return '';
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    });
  } catch {
    return iso;
  }
};

export const TripsDrawer: React.FC<TripsDrawerProps> = ({
  isOpen,
  onClose,
  onSelectTrip,
  onTripDeleted,
}) => {
  const [trips, setTrips] = useState<TripSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setTrips(await listTrips());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load saved trips.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (isOpen) load();
  }, [isOpen, load]);

  const panelRef = useModalA11y(isOpen, onClose);

  if (!isOpen) return null;

  const handleDelete = async (event: React.MouseEvent, threadId: string) => {
    event.stopPropagation();
    setDeleting(threadId);
    setError(null);
    try {
      await deleteTrip(threadId);
      setTrips((prev) => prev.filter((trip) => trip.thread_id !== threadId));
      onTripDeleted?.(threadId);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not delete this trip.');
    } finally {
      setDeleting(null);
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
        aria-labelledby="trips-title"
        tabIndex={-1}
        className="relative z-10 flex w-full max-w-md flex-col overflow-y-auto border-l border-line bg-paper p-6 shadow-2xl outline-none"
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-line pb-4">
          <div className="flex items-center gap-2.5">
            <div className="rounded-full border border-terracotta/25 bg-terracotta/10 p-2 text-terracotta">
              <History className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h3
                id="trips-title"
                className="font-display text-xl font-semibold tracking-tight text-ink"
              >
                My Trips
              </h3>
              <p className="text-xs text-muted">Plans and conversations you can reopen</p>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={load}
              disabled={loading}
              aria-label="Refresh saved trips"
              title="Refresh saved trips"
              className="rounded-full border border-line bg-cream p-2 text-muted transition hover:border-terracotta/30 hover:text-ink disabled:opacity-50"
            >
              <RefreshCw
                aria-hidden="true"
                className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`}
              />
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close saved trips"
              title="Close"
              className="rounded-full border border-line bg-cream p-2 text-muted transition hover:border-terracotta/30 hover:text-ink"
            >
              <X aria-hidden="true" className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="mt-4 flex-1 space-y-3">
          {error && (
            <div
              role="alert"
              className="rounded-xl border border-terracotta/30 bg-terracotta/[0.06] px-3 py-2 text-xs text-terracotta"
            >
              {error}
            </div>
          )}

          {loading && trips.length === 0 && (
            <div
              role="status"
              aria-live="polite"
              className="flex flex-col items-center justify-center py-16 text-muted"
            >
              <Loader2
                aria-hidden="true"
                className="mb-3 h-6 w-6 animate-spin text-terracotta"
              />
              <p className="text-xs">Loading saved trips...</p>
            </div>
          )}

          {!loading && trips.length === 0 && (
            <div className="flex flex-col items-center justify-center py-16 text-center">
              <div className="mb-3 rounded-full border border-line bg-cream p-3">
                <History aria-hidden="true" className="h-6 w-6 text-muted" />
              </div>
              <p className="font-display text-base font-semibold text-ink">
                No saved trips yet
              </p>
              <p className="mt-1 max-w-[250px] text-xs leading-relaxed text-muted">
                Start a conversation or generate a plan and it will appear here automatically. You can reopen it any time to continue.
              </p>
            </div>
          )}

          {trips.map((trip) => {
            const isDeleting = deleting === trip.thread_id;

            return (
              <div
                key={trip.thread_id}
                className="group flex items-start gap-3 rounded-xl border border-line bg-cream p-4 shadow-paper transition-all hover:border-terracotta/40"
              >
                <button
                  type="button"
                  onClick={() => onSelectTrip(trip.thread_id)}
                  aria-label={`Open ${trip.title || trip.destination}`}
                  className="min-w-0 flex-1 rounded-lg text-left"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <MapPin
                        aria-hidden="true"
                        className="h-3.5 w-3.5 flex-shrink-0 text-terracotta"
                      />
                      <h4 className="truncate text-sm font-semibold text-ink group-hover:text-terracotta">
                        {trip.title || trip.destination}
                      </h4>
                      {trip.status !== 'completed' && (
                        <span className="flex-shrink-0 rounded-full border border-marigold/50 bg-marigold/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-[#8A5A00]">
                          Draft
                        </span>
                      )}
                    </div>

                    <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted">
                      {trip.duration_label && (
                        <span className="inline-flex items-center gap-1">
                          <CalendarDays aria-hidden="true" className="h-3 w-3 text-muted" />
                          {trip.duration_label}
                        </span>
                      )}
                      {trip.estimated_budget && (
                        <span className="inline-flex items-center gap-1">
                          <Wallet aria-hidden="true" className="h-3 w-3 text-muted" />
                          {trip.estimated_budget}
                        </span>
                      )}
                    </div>

                    <p className="mt-1 text-[10px] uppercase tracking-wider text-muted">
                      Updated {formatDate(trip.updated_at)}
                    </p>
                  </div>
                </button>

                <div className="flex flex-shrink-0 items-center gap-1">
                  <button
                    type="button"
                    onClick={(event) => handleDelete(event, trip.thread_id)}
                    disabled={isDeleting}
                    aria-label={`Delete ${trip.title || trip.destination}`}
                    title="Delete trip"
                    className="rounded-full p-2 text-muted transition hover:bg-terracotta/10 hover:text-terracotta disabled:opacity-50"
                  >
                    {isDeleting ? (
                      <Loader2 aria-hidden="true" className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Trash2 aria-hidden="true" className="h-3.5 w-3.5" />
                    )}
                  </button>
                  <ArrowRight
                    aria-hidden="true"
                    className="h-4 w-4 text-muted transition group-hover:text-terracotta"
                  />
                </div>
              </div>
            );
          })}
        </div>

        <p className="mt-4 border-t border-line pt-4 text-[11px] leading-relaxed text-muted">
          Sessions are saved automatically after each turn. Trips are stored on this device; clearing browser data or switching devices starts a fresh profile.
        </p>
      </div>
    </div>
  );
};

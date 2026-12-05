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
        className="fixed inset-0 bg-black/60 backdrop-blur-sm transition-opacity"
        onClick={onClose}
      />

      {/* Slide-over panel */}
      <div className="relative z-10 w-full max-w-md bg-slate-900/95 border-l border-slate-800 p-6 overflow-y-auto shadow-2xl flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between pb-4 border-b border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-blue-500/10 border border-blue-500/20 text-blue-400">
              <History className="h-5 w-5" />
            </div>
            <div>
              <h3 className="text-base font-bold text-white tracking-tight">My Trips</h3>
              <p className="text-xs text-slate-400">Saved plans and conversations you can reopen</p>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={load}
              disabled={loading}
              title="Refresh saved trips"
              className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-400 hover:text-white transition disabled:opacity-50"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            </button>
            <button
              type="button"
              onClick={onClose}
              title="Close"
              className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-400 hover:text-white transition"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="mt-4 flex-1 space-y-3">
          {error && (
            <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}

          {loading && trips.length === 0 && (
            <div className="flex flex-col items-center justify-center py-16 text-slate-400">
              <Loader2 className="h-6 w-6 animate-spin text-blue-400 mb-3" />
              <p className="text-xs">Loading saved trips...</p>
            </div>
          )}

          {!loading && trips.length === 0 && (
            <div className="flex flex-col items-center justify-center py-16 text-center">
              <div className="p-3 rounded-2xl bg-slate-800/60 border border-slate-800 mb-3">
                <History className="h-6 w-6 text-slate-500" />
              </div>
              <p className="text-sm font-semibold text-slate-300">No saved trips yet</p>
              <p className="mt-1 max-w-[250px] text-xs text-slate-500 leading-relaxed">
                Start a conversation or generate a plan and it will appear here automatically. You can reopen it any time to continue.
              </p>
            </div>
          )}

          {trips.map((trip) => {
            const isDeleting = deleting === trip.thread_id;

            return (
              <div
                key={trip.thread_id}
                role="button"
                tabIndex={0}
                onClick={() => onSelectTrip(trip.thread_id)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    onSelectTrip(trip.thread_id);
                  }
                }}
                className="group cursor-pointer rounded-2xl border border-slate-800 bg-slate-900/60 hover:bg-slate-900 hover:border-blue-500/40 p-4 transition-all"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <MapPin className="h-3.5 w-3.5 text-blue-400 flex-shrink-0" />
                      <h4 className="truncate text-sm font-semibold text-white group-hover:text-blue-200">
                        {trip.title || trip.destination}
                      </h4>
                      {trip.status !== 'completed' && (
                        <span className="flex-shrink-0 rounded-full border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-300">
                          Draft
                        </span>
                      )}
                    </div>

                    <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-400">
                      {trip.duration_label && (
                        <span className="inline-flex items-center gap-1">
                          <CalendarDays className="h-3 w-3 text-slate-500" />
                          {trip.duration_label}
                        </span>
                      )}
                      {trip.estimated_budget && (
                        <span className="inline-flex items-center gap-1">
                          <Wallet className="h-3 w-3 text-slate-500" />
                          {trip.estimated_budget}
                        </span>
                      )}
                    </div>

                    <p className="mt-1 text-[10px] uppercase tracking-wider text-slate-600">
                      Updated {formatDate(trip.updated_at)}
                    </p>
                  </div>

                  <div className="flex flex-shrink-0 items-center gap-1">
                    <button
                      type="button"
                      onClick={(event) => handleDelete(event, trip.thread_id)}
                      disabled={isDeleting}
                      title="Delete trip"
                      className="p-2 rounded-lg text-slate-500 hover:text-rose-300 hover:bg-rose-500/10 transition disabled:opacity-50"
                    >
                      {isDeleting ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Trash2 className="h-3.5 w-3.5" />
                      )}
                    </button>
                    <span className="p-2 rounded-lg text-slate-600 group-hover:text-blue-400 transition">
                      <ArrowRight className="h-4 w-4" />
                    </span>
                  </div>
                </div>
              </div>
            );
          })}
        </div>

        <p className="pt-4 mt-4 border-t border-slate-800 text-[11px] text-slate-500 leading-relaxed">
          Sessions are saved automatically after each turn. Trips are stored on this device; clearing browser data or switching devices starts a fresh profile.
        </p>
      </div>
    </div>
  );
};

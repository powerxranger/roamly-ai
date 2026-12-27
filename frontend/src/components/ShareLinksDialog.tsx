import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Check,
  Copy,
  ExternalLink,
  Link2,
  Loader2,
  Trash2,
  X,
} from 'lucide-react';
import {
  ApiError,
  listShareLinks,
  revokeAllShareLinks,
  revokeShareLink,
} from '../api';
import { SharedLinkSummary } from '../types';
import { useModalA11y } from '../hooks/useModalA11y';

interface ShareLinksDialogProps {
  isOpen: boolean;
  onClose: () => void;
  threadId: string;
  destination: string;
  onLinksChange?: (hasLinks: boolean) => void;
}

const formatDate = (iso?: string | null) => {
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

export const ShareLinksDialog: React.FC<ShareLinksDialogProps> = ({
  isOpen,
  onClose,
  threadId,
  destination,
  onLinksChange,
}) => {
  const [links, setLinks] = useState<SharedLinkSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [revokingToken, setRevokingToken] = useState<string | null>(null);
  const [revokingAll, setRevokingAll] = useState(false);
  const [copiedToken, setCopiedToken] = useState<string | null>(null);
  const copiedTimerRef = useRef<number | undefined>(undefined);

  const panelRef = useModalA11y(isOpen, onClose);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const nextLinks = await listShareLinks(threadId);
      setLinks(nextLinks);
      onLinksChange?.(nextLinks.length > 0);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load shared links.');
    } finally {
      setLoading(false);
    }
  }, [threadId, onLinksChange]);

  useEffect(() => {
    if (!isOpen) return;
    setCopiedToken(null);
    load();
  }, [isOpen, load]);

  useEffect(
    () => () => {
      if (copiedTimerRef.current) {
        window.clearTimeout(copiedTimerRef.current);
      }
    },
    []
  );

  if (!isOpen) return null;

  const showCopied = (token: string) => {
    setCopiedToken(token);
    if (copiedTimerRef.current) {
      window.clearTimeout(copiedTimerRef.current);
    }
    copiedTimerRef.current = window.setTimeout(() => {
      copiedTimerRef.current = undefined;
      setCopiedToken(null);
    }, 2000);
  };

  const handleCopy = async (link: SharedLinkSummary) => {
    const url = `${window.location.origin}/share/${link.token}`;
    try {
      await navigator.clipboard.writeText(url);
    } catch {
      window.prompt('Copy this share link', url);
    }
    showCopied(link.token);
  };

  const handleRevoke = async (link: SharedLinkSummary) => {
    setRevokingToken(link.token);
    setError(null);
    try {
      await revokeShareLink(threadId, link.token);
      const remaining = links.filter((item) => item.token !== link.token);
      setLinks(remaining);
      onLinksChange?.(remaining.length > 0);
      if (copiedToken === link.token) {
        setCopiedToken(null);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not revoke this link.');
    } finally {
      setRevokingToken(null);
    }
  };

  const handleRevokeAll = async () => {
    setRevokingAll(true);
    setError(null);
    try {
      await revokeAllShareLinks(threadId);
      setLinks([]);
      setCopiedToken(null);
      onLinksChange?.(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not stop sharing.');
    } finally {
      setRevokingAll(false);
    }
  };

  const busy = revokingAll || Boolean(revokingToken);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 sm:p-6">
      <div
        aria-hidden="true"
        className="fixed inset-0 bg-ink/40 backdrop-blur-sm"
        onClick={onClose}
      />

      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="share-links-title"
        tabIndex={-1}
        className="relative z-10 flex max-h-[85vh] w-full max-w-xl flex-col overflow-hidden rounded-2xl border border-line bg-paper shadow-2xl outline-none"
      >
        <div className="flex items-start justify-between gap-4 border-b border-line p-5 sm:p-6">
          <div className="flex min-w-0 items-start gap-3">
            <div className="shrink-0 rounded-full border border-terracotta/25 bg-terracotta/10 p-2.5 text-terracotta">
              <Link2 aria-hidden="true" className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <h3
                id="share-links-title"
                className="font-display text-xl font-semibold tracking-tight text-ink"
              >
                Shared links
              </h3>
              <p className="mt-0.5 break-words text-xs leading-relaxed text-muted">
                Manage public links for {destination}. Chat stays private.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close shared links"
            title="Close"
            className="shrink-0 rounded-full border border-line bg-cream p-2 text-muted transition hover:border-terracotta/30 hover:text-ink"
          >
            <X aria-hidden="true" className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 sm:p-6">
          {error && (
            <div
              role="alert"
              className="mb-4 rounded-xl border border-terracotta/30 bg-terracotta/[0.06] px-3 py-2 text-xs text-terracotta"
            >
              {error}
            </div>
          )}

          {loading && links.length === 0 && (
            <div
              role="status"
              aria-live="polite"
              className="flex flex-col items-center justify-center py-12 text-muted"
            >
              <Loader2 aria-hidden="true" className="mb-3 h-5 w-5 animate-spin text-terracotta" />
              <p className="text-xs">Loading shared links...</p>
            </div>
          )}

          {!loading && !error && links.length === 0 && (
            <div className="flex flex-col items-center justify-center py-10 text-center">
              <div className="mb-3 rounded-full border border-line bg-cream p-3">
                <Link2 aria-hidden="true" className="h-5 w-5 text-muted" />
              </div>
              <p className="font-display text-base font-semibold text-ink">
                No active shared links
              </p>
              <p className="mt-1 max-w-[300px] text-xs leading-relaxed text-muted">
                Use Share on an itinerary card to create a read-only link. Come back here any
                time to copy or revoke it.
              </p>
            </div>
          )}

          {links.length > 0 && (
            <div className="space-y-3">
              {links.map((link) => {
                const isRevoking = revokingToken === link.token;
                const isCopied = copiedToken === link.token;
                return (
                  <div
                    key={link.token}
                    className="rounded-xl border border-line bg-cream p-4"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p
                          className="break-words font-display text-base font-semibold leading-snug text-ink"
                          title={link.destination}
                        >
                          {link.destination}
                        </p>
                        <p className="mt-0.5 text-[11px] text-muted">
                          {link.duration_label ? `${link.duration_label} · ` : ''}
                          Shared {formatDate(link.created_at)}
                        </p>
                      </div>

                      <button
                        type="button"
                        onClick={() => handleRevoke(link)}
                        disabled={busy}
                        aria-label={`Revoke shared link for ${link.destination}`}
                        className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-terracotta/25 bg-terracotta/5 px-3 py-1.5 text-[11px] font-semibold text-terracotta transition hover:border-terracotta/50 hover:bg-terracotta/10 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {isRevoking ? (
                          <Loader2 aria-hidden="true" className="h-3 w-3 animate-spin" />
                        ) : (
                          <Trash2 aria-hidden="true" className="h-3 w-3" />
                        )}
                        <span>Revoke</span>
                      </button>
                    </div>

                    <div className="mt-3 flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => handleCopy(link)}
                        disabled={busy}
                        className="inline-flex items-center gap-1.5 rounded-full border border-line bg-paper px-3 py-1.5 text-[11px] font-semibold text-ink transition hover:border-terracotta/30 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {isCopied ? (
                          <Check aria-hidden="true" className="h-3 w-3 text-forest" />
                        ) : (
                          <Copy aria-hidden="true" className="h-3 w-3 text-muted" />
                        )}
                        <span className={isCopied ? 'text-forest' : ''}>
                          {isCopied ? 'Copied' : 'Copy link'}
                        </span>
                      </button>

                      <a
                        href={`/share/${link.token}`}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1.5 rounded-full border border-line bg-paper px-3 py-1.5 text-[11px] font-semibold text-ink transition hover:border-terracotta/30 hover:text-terracotta"
                      >
                        <ExternalLink aria-hidden="true" className="h-3 w-3 text-muted" />
                        <span>Open</span>
                      </a>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {links.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line bg-cream/60 p-5 sm:px-6">
            <p className="max-w-[280px] text-[11px] leading-relaxed text-muted">
              Revoked links stop working immediately. Each link shows the plan version it was
              created from.
            </p>
            <button
              type="button"
              onClick={handleRevokeAll}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-full border border-terracotta/30 bg-paper px-3.5 py-2 text-xs font-semibold text-terracotta transition hover:border-terracotta/60 hover:bg-terracotta/10 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {revokingAll ? (
                <Loader2 aria-hidden="true" className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Trash2 aria-hidden="true" className="h-3.5 w-3.5" />
              )}
              <span>{revokingAll ? 'Stopping...' : 'Stop all sharing'}</span>
            </button>
          </div>
        )}
      </div>
    </div>
  );
};

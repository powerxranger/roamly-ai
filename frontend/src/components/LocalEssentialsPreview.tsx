import React from 'react';
import { ArrowRight, Gift, Languages, MessageCircle, ShieldAlert, Wallet } from 'lucide-react';
import { ParsedEssentials } from '../types';
import { InlineMarkdown } from './MarkdownRenderer';

interface LocalEssentialsPreviewProps {
  essentials: ParsedEssentials;
  onOpen?: () => void;
}

const cardClass = 'flex h-full flex-col rounded-xl border border-line bg-paper p-4';
const headerClass =
  'flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-muted';

export const LocalEssentialsPreview: React.FC<LocalEssentialsPreviewProps> = ({
  essentials,
  onOpen,
}) => {
  const { phrases, etiquette, souvenirs, cash, emergency } = essentials;
  const hasCash = Boolean(cash.dailyRange || cash.currency || cash.cardAcceptance);
  const showEtiquette = phrases.length === 0 && etiquette.length > 0;

  return (
    <div className="rounded-2xl border border-line bg-cream p-5 shadow-paper">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
            <Languages className="h-4 w-4" />
            <span>Local essentials</span>
          </div>
          <h3 className="mt-1 font-display text-xl font-semibold tracking-tight text-ink">
            Phrases, cash, souvenirs & emergency contacts
          </h3>
        </div>
        {onOpen && (
          <button
            type="button"
            onClick={onOpen}
            className="flex items-center gap-1.5 rounded-full border border-terracotta/20 bg-terracotta/5 px-3.5 py-2 text-xs font-semibold text-terracotta transition hover:border-terracotta/40"
          >
            <span>Open local guide</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {phrases.length > 0 ? (
          <div className={cardClass}>
            <div className={headerClass}>
              <MessageCircle className="h-3 w-3" />
              <span>Say it</span>
            </div>
            <ul className="mt-2 space-y-2">
              {phrases.slice(0, 3).map((phrase, index) => (
                <li key={`${phrase.local}-${index}`}>
                  <div className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5">
                    <span className="font-display text-base font-semibold leading-snug text-ink">
                      {phrase.local}
                    </span>
                    <span className="text-[11px] text-muted">{phrase.english}</span>
                  </div>
                  {phrase.pronunciation && (
                    <p className="text-[11px] italic text-muted">{phrase.pronunciation}</p>
                  )}
                </li>
              ))}
            </ul>
          </div>
        ) : showEtiquette ? (
          <div className={cardClass}>
            <div className={headerClass}>
              <Languages className="h-3 w-3" />
              <span>Etiquette</span>
            </div>
            <ul className="mt-2 space-y-1.5">
              {etiquette.slice(0, 2).map((tip, index) => (
                <li key={`${tip}-${index}`} className="text-xs leading-relaxed text-ink/90">
                  <InlineMarkdown content={tip} />
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {souvenirs.length > 0 && (
          <div className={cardClass}>
            <div className={headerClass}>
              <Gift className="h-3 w-3" />
              <span>Bring home</span>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {souvenirs.slice(0, 4).map((souvenir, index) => (
                <span
                  key={`${souvenir.item}-${index}`}
                  className="inline-flex max-w-full rounded-full border border-line bg-cream px-2.5 py-1 text-xs font-medium text-ink/90"
                >
                  <span className="break-anywhere">{souvenir.item}</span>
                </span>
              ))}
              {souvenirs.length > 4 && (
                <span className="inline-flex items-center px-1 text-[11px] text-muted">
                  +{souvenirs.length - 4} more
                </span>
              )}
            </div>
          </div>
        )}

        {hasCash && (
          <div className={cardClass}>
            <div className={headerClass}>
              <Wallet className="h-3 w-3" />
              <span>Daily cash</span>
            </div>
            {cash.dailyRange && (
              <p className="mt-2 font-display text-lg font-semibold leading-snug text-ink">
                {cash.dailyRange}
              </p>
            )}
            {cash.currency && <p className="text-xs text-muted">{cash.currency}</p>}
            {cash.cardAcceptance && (
              <p className="mt-2 line-clamp-3 text-xs leading-relaxed text-ink/80">
                <InlineMarkdown content={cash.cardAcceptance} />
              </p>
            )}
          </div>
        )}

        {emergency.length > 0 && (
          <div className={cardClass}>
            <div className={headerClass}>
              <ShieldAlert className="h-3 w-3" />
              <span>Emergency</span>
            </div>
            <ul className="mt-2 space-y-1.5">
              {emergency.slice(0, 4).map((contact, index) => (
                <li
                  key={`${contact.label}-${index}`}
                  className="flex items-baseline justify-between gap-2"
                >
                  <span className="break-anywhere text-[11px] text-muted">{contact.label}</span>
                  <a
                    href={`tel:${contact.number.replace(/\s/g, '')}`}
                    className="break-anywhere font-display text-sm font-semibold text-ink transition hover:text-terracotta"
                  >
                    {contact.number}
                  </a>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  );
};

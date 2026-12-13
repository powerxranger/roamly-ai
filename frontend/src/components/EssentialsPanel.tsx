import React from 'react';
import {
  CalendarDays,
  Coins,
  Gift,
  Info,
  Languages,
  MapPin,
  MessageCircle,
  Phone,
  Plug,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
  Train,
  Wallet,
  Wifi,
} from 'lucide-react';
import { ParsedEssentials } from '../types';
import { InlineMarkdown } from './MarkdownRenderer';

interface EssentialsPanelProps {
  essentials: ParsedEssentials;
  destination: string;
  printMode?: boolean;
}

const cardClass = 'rounded-2xl border border-line bg-cream p-6 shadow-paper';

export function hasEssentialsContent(essentials: ParsedEssentials): boolean {
  return (
    essentials.phrases.length > 0 ||
    essentials.etiquette.length > 0 ||
    essentials.souvenirs.length > 0 ||
    Boolean(
      essentials.cash.currency ||
        essentials.cash.dailyRange ||
        essentials.cash.cardAcceptance ||
        essentials.cash.notes.length,
    ) ||
    Boolean(
      essentials.connectivity.simAndEsim ||
        essentials.connectivity.plugsAndVoltage ||
        essentials.connectivity.transitCard ||
        essentials.connectivity.usefulApps.length,
    ) ||
    essentials.safety.length > 0 ||
    essentials.emergency.length > 0
  );
}

export const EssentialsPanel: React.FC<EssentialsPanelProps> = ({
  essentials,
  destination,
  printMode = false,
}) => {
  const {
    phrases,
    etiquette,
    souvenirs,
    cash,
    connectivity,
    safety,
    emergency,
    emergencyNote,
    researchedOn,
  } = essentials;

  const hasConnectivity = Boolean(
    connectivity.simAndEsim ||
      connectivity.plugsAndVoltage ||
      connectivity.transitCard ||
      connectivity.usefulApps.length,
  );

  if (!hasEssentialsContent(essentials)) {
    return (
      <div className={cardClass}>
        <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
          <Languages className="h-4 w-4" />
          <span>Local know-how</span>
        </div>
        <p className="mt-3 text-sm text-muted">
          Local essentials were not generated for this plan. Ask follow-up questions in the chat
          to get phrases, etiquette, souvenirs, cash, connectivity, or safety guidance for{' '}
          {destination}.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <span className="text-[11px] font-bold uppercase tracking-[0.18em] text-terracotta">
            Local know-how
          </span>
          <h3 className="font-display text-2xl font-semibold tracking-tight text-ink">
            Destination essentials for {destination}
          </h3>
          <p className="mt-1 text-sm text-muted">
            The practical bits a first-time visitor needs: how to say it, what to buy, how much cash
            to carry, how to get connected, and who to call.
          </p>
        </div>
        {researchedOn && (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-cream px-3 py-1 font-mono text-[10px] uppercase tracking-wider text-muted">
            <CalendarDays className="h-3 w-3" />
            Researched {researchedOn}
          </span>
        )}
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* Phrasebook */}
        {phrases.length > 0 && (
          <div className={`${cardClass} lg:col-span-2`}>
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
              <MessageCircle className="h-4 w-4" />
              <span>Phrasebook</span>
            </div>
            <p className="mt-1 text-xs text-muted">
              A few phrases go a long way. Read the pronunciation, then try the local script.
            </p>

            <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
              {phrases.map((phrase, index) => (
                <div
                  key={`${phrase.local}-${index}`}
                  className="rounded-xl border border-line bg-paper p-4"
                >
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                    <p className="font-display text-lg font-semibold leading-snug text-ink">
                      {phrase.local}
                    </p>
                    <span className="text-sm font-medium text-muted">{phrase.english}</span>
                  </div>
                  {phrase.pronunciation && (
                    <p className="mt-1 text-xs italic text-muted">
                      Say it: {phrase.pronunciation}
                    </p>
                  )}
                  {phrase.usage && (
                    <p className="mt-2 text-xs leading-relaxed text-ink/80">{phrase.usage}</p>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Etiquette */}
        {etiquette.length > 0 && (
          <div className={cardClass}>
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
              <Info className="h-4 w-4" />
              <span>Etiquette & tipping</span>
            </div>
            <ul className="mt-4 space-y-3">
              {etiquette.map((tip, index) => (
                <li key={`${tip}-${index}`} className="flex items-start gap-2.5 text-sm text-ink/90">
                  <span className="mt-1.5 h-1.5 w-1.5 flex-shrink-0 rounded-full bg-marigold" />
                  <span><InlineMarkdown content={tip} /></span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Cash */}
        {(cash.currency || cash.dailyRange || cash.cardAcceptance || cash.notes.length > 0) && (
          <div className={cardClass}>
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
              <Wallet className="h-4 w-4" />
              <span>Cash & payments</span>
            </div>

            <div className="mt-4 space-y-3">
              {cash.dailyRange && (
                <div className="rounded-xl border border-line bg-paper p-4">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-muted">
                    Typical cash per person per day
                  </div>
                  <div className="mt-1 flex items-center gap-2 font-display text-xl font-semibold text-ink">
                    <Coins className="h-4 w-4 text-marigold" />
                    <span>{cash.dailyRange}</span>
                  </div>
                  {cash.currency && (
                    <div className="mt-1 text-xs text-muted">{cash.currency}</div>
                  )}
                </div>
              )}

              {cash.cardAcceptance && (
                <p className="text-sm leading-relaxed text-ink/90">
                  <InlineMarkdown content={cash.cardAcceptance} />
                </p>
              )}

              {cash.notes.length > 0 && (
                <ul className="space-y-2">
                  {cash.notes.map((note, index) => (
                    <li key={`${note}-${index}`} className="flex items-start gap-2.5 text-xs text-ink/80">
                      <span className="mt-1.5 h-1.5 w-1.5 flex-shrink-0 rounded-full bg-marigold" />
                      <span><InlineMarkdown content={note} /></span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}

        {/* Connectivity */}
        {hasConnectivity && (
          <div className={cardClass}>
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
              <Wifi className="h-4 w-4" />
              <span>Connectivity & getting around</span>
            </div>

            <div className="mt-4 space-y-3">
              {connectivity.simAndEsim && (
                <div className="flex items-start gap-2.5 text-sm text-ink/90">
                  <Smartphone className="mt-0.5 h-4 w-4 flex-shrink-0 text-muted" />
                  <div>
                    <div className="text-[10px] font-bold uppercase tracking-wider text-muted">
                      SIM / eSIM
                    </div>
                    <p className="mt-0.5">
                      <InlineMarkdown content={connectivity.simAndEsim} />
                    </p>
                  </div>
                </div>
              )}

              {connectivity.plugsAndVoltage && (
                <div className="flex items-start gap-2.5 text-sm text-ink/90">
                  <Plug className="mt-0.5 h-4 w-4 flex-shrink-0 text-muted" />
                  <div>
                    <div className="text-[10px] font-bold uppercase tracking-wider text-muted">
                      Plugs & voltage
                    </div>
                    <p className="mt-0.5">
                      <InlineMarkdown content={connectivity.plugsAndVoltage} />
                    </p>
                  </div>
                </div>
              )}

              {connectivity.transitCard && (
                <div className="flex items-start gap-2.5 text-sm text-ink/90">
                  <Train className="mt-0.5 h-4 w-4 flex-shrink-0 text-muted" />
                  <div>
                    <div className="text-[10px] font-bold uppercase tracking-wider text-muted">
                      Transit card
                    </div>
                    <p className="mt-0.5">
                      <InlineMarkdown content={connectivity.transitCard} />
                    </p>
                  </div>
                </div>
              )}

              {connectivity.usefulApps.length > 0 && (
                <div>
                  <div className="text-[10px] font-bold uppercase tracking-wider text-muted">
                    Useful apps
                  </div>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {connectivity.usefulApps.map((app, index) => (
                      <span
                        key={`${app}-${index}`}
                        className="inline-flex items-center gap-1 rounded-full border border-line bg-paper px-2.5 py-1 text-xs font-medium text-ink/90"
                      >
                        <Smartphone className="h-3 w-3 text-muted" />
                        {app}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Safety */}
        {safety.length > 0 && (
          <div className={cardClass}>
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
              <ShieldCheck className="h-4 w-4" />
              <span>Safety & scams</span>
            </div>
            <ul className="mt-4 space-y-3">
              {safety.map((tip, index) => (
                <li key={`${tip}-${index}`} className="flex items-start gap-2.5 text-sm text-ink/90">
                  <span className="mt-1.5 h-1.5 w-1.5 flex-shrink-0 rounded-full bg-marigold" />
                  <span><InlineMarkdown content={tip} /></span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Souvenirs */}
        {souvenirs.length > 0 && (
          <div className={`${cardClass} lg:col-span-2`}>
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
              <Gift className="h-4 w-4" />
              <span>What to bring home</span>
            </div>
            <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {souvenirs.map((souvenir, index) => (
                <div
                  key={`${souvenir.item}-${index}`}
                  className="rounded-xl border border-line bg-paper p-4"
                >
                  <p className="font-display text-base font-semibold leading-snug text-ink">
                    {souvenir.item}
                  </p>
                  {souvenir.whereToBuy && (
                    <p className="mt-1.5 flex items-start gap-1.5 text-xs text-muted">
                      <MapPin className="mt-0.5 h-3 w-3 flex-shrink-0" />
                      <span>{souvenir.whereToBuy}</span>
                    </p>
                  )}
                  {souvenir.note && (
                    <p className="mt-2 text-xs leading-relaxed text-ink/80">{souvenir.note}</p>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Emergency contacts */}
      <div className="rounded-2xl border border-terracotta/30 bg-terracotta/5 p-6 shadow-paper">
        <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
          <ShieldAlert className="h-4 w-4" />
          <span>Emergency contacts</span>
        </div>

        {emergency.length > 0 ? (
          <div className="mt-4 flex flex-wrap gap-3">
            {emergency.map((contact, index) => (
              <div
                key={`${contact.label}-${index}`}
                className="min-w-[150px] flex-1 rounded-xl border border-terracotta/20 bg-cream p-4"
              >
                <div className="text-[10px] font-bold uppercase tracking-wider text-muted">
                  {contact.label}
                </div>
                {printMode ? (
                  <div className="mt-1 font-display text-2xl font-semibold text-ink">
                    {contact.number}
                  </div>
                ) : (
                  <a
                    href={`tel:${contact.number.replace(/\s/g, '')}`}
                    className="mt-1 flex items-center gap-2 font-display text-2xl font-semibold text-ink transition hover:text-terracotta"
                  >
                    <Phone className="h-4 w-4" />
                    <span>{contact.number}</span>
                  </a>
                )}
                {contact.note && <p className="mt-1 text-xs text-muted">{contact.note}</p>}
                {contact.source &&
                  (contact.source.startsWith('http') && !printMode ? (
                    <a
                      href={contact.source}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-1 block truncate text-[10px] text-muted underline decoration-dotted hover:text-terracotta"
                      title={contact.source}
                    >
                      Source: {contact.source}
                    </a>
                  ) : (
                    <p className="mt-1 break-all text-[10px] text-muted">
                      Source: {contact.source}
                    </p>
                  ))}
              </div>
            ))}
          </div>
        ) : null}

        {emergencyNote && (
          <p className="mt-4 text-xs leading-relaxed text-muted">{emergencyNote}</p>
        )}
      </div>
    </div>
  );
};

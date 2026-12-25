import React, { useState } from 'react';
import { ArrowRight } from 'lucide-react';

interface SamplePromptsProps {
  onSelectPrompt: (prompt: string) => void;
  disabled?: boolean;
}

const SAMPLE_PROMPTS = [
  {
    title: 'Paris Romantic Escape',
    query: "My partner and I are flying from New York to Paris for 5 days in April with about $2,800 total — we'd love a boutique hotel, good cafés, museums, and a Seine cruise.",
    emoji: '🗼',
    tag: 'Romantic',
    image: '/postcards/paris.jpg',
  },
  {
    title: 'Thailand Island Escape',
    query: "I'm a solo backpacker heading from Sydney to Thailand for 10 days in February on a budget — Bangkok, Phuket, and Koh Lanta for beaches, street food, and island hopping.",
    emoji: '🏝️',
    tag: 'Coastal',
    image: '/postcards/thailand.jpg',
  },
  {
    title: 'Japan Cherry Blossoms',
    query: "We're a family of four flying from Singapore to Tokyo and Kyoto for 7 days in late March, mid-range — we'd like temples, cherry blossoms, local food, and trains between cities.",
    emoji: '🌸',
    tag: 'Spring',
    image: '/postcards/japan.jpg',
  },
  {
    title: 'Rajasthan Heritage Trail',
    query: "My partner and I want 7 days in Rajasthan from Delhi in November, mid-range — heritage hotels, forts, local food, and trains between Jaipur, Jodhpur, and Udaipur.",
    emoji: '🏰',
    tag: 'Heritage & Rail',
    image: '/postcards/rajasthan.jpg',
  },
];

const QUICK_WEEKEND_PROMPT =
  'Weekend getaway from Mumbai to Goa in December — beaches, seafood, shacks, and a little nightlife.';

export const SamplePrompts: React.FC<SamplePromptsProps> = ({ onSelectPrompt, disabled }) => {
  const [failed, setFailed] = useState<Record<string, boolean>>({});

  return (
    <div className="w-full">
      <div className="mb-3 px-1">
        <h2 className="flex items-center gap-2 font-display text-lg font-semibold text-ink">
          <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-marigold" />
          Postcards from somewhere new
        </h2>
        <p className="mt-1 text-[11px] text-muted">
          Pick a starting point, then make it yours in the prompt.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {SAMPLE_PROMPTS.map((sample) => {
          const showImage = Boolean(sample.image) && !failed[sample.title];

          return (
            <button
              key={sample.title}
              type="button"
              disabled={disabled}
              onClick={() => onSelectPrompt(sample.query)}
              className="group flex flex-col overflow-hidden rounded-xl border border-line bg-cream text-left shadow-paper transition-all duration-300 hover:-translate-y-0.5 hover:border-terracotta/40 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <div className="relative h-32 w-full overflow-hidden bg-paper">
                {showImage ? (
                  <img
                    src={sample.image}
                    alt={sample.title}
                    loading="eager"
                    decoding="async"
                    onError={() =>
                      setFailed((prev) => ({ ...prev, [sample.title]: true }))
                    }
                    className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
                  />
                ) : (
                  <div className="flex h-full items-center justify-center bg-paper text-4xl">
                    {sample.emoji}
                  </div>
                )}

                <div className="absolute inset-0 bg-gradient-to-t from-ink/65 via-ink/10 to-transparent" />

                <span className="absolute left-3 top-3 rounded-full border border-cream/30 bg-ink/55 px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.18em] text-cream">
                  {sample.tag}
                </span>
                <span className="absolute right-3 top-3 flex h-8 w-8 items-center justify-center rounded-sm border border-dashed border-cream/60 bg-ink/50 text-base">
                  {sample.emoji}
                </span>
              </div>

              <div className="flex flex-1 flex-col p-4">
                <span className="block font-display text-lg font-semibold leading-snug text-ink group-hover:text-terracotta">
                  {sample.title}
                </span>

                <span className="mt-1.5 line-clamp-2 block text-[11px] leading-relaxed text-muted">
                  {sample.query}
                </span>

                <div className="mt-auto flex items-center gap-1 pt-3 text-[11px] font-semibold text-terracotta">
                  <span>Open postcard</span>
                  <ArrowRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" />
                </div>
              </div>
            </button>
          );
        })}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-dashed border-line bg-cream/60 px-3 py-2.5">
        <span className="rounded-full bg-marigold/15 px-2 py-1 font-mono text-[9px] uppercase tracking-[0.16em] text-terracotta">
          Quick weekend
        </span>
        <button
          type="button"
          disabled={disabled}
          onClick={() => onSelectPrompt(QUICK_WEEKEND_PROMPT)}
          aria-label={`Try a quick weekend trip: ${QUICK_WEEKEND_PROMPT}`}
          className="group inline-flex min-w-0 flex-1 items-center gap-1.5 text-left text-[11px] font-medium leading-relaxed text-ink transition hover:text-terracotta disabled:cursor-not-allowed disabled:opacity-50"
        >
          <span className="break-words">{QUICK_WEEKEND_PROMPT}</span>
          <ArrowRight className="h-3 w-3 shrink-0 transition-transform group-hover:translate-x-0.5" />
        </button>
      </div>

      <p className="mt-2.5 px-1 text-[10px] text-muted">
        Photos via{' '}
        <a
          href="https://commons.wikimedia.org"
          target="_blank"
          rel="noopener noreferrer"
          className="underline underline-offset-2 hover:text-terracotta"
        >
          Wikimedia Commons
        </a>
        .
      </p>
    </div>
  );
};

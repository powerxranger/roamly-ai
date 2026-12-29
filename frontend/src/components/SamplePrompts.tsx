import React from 'react';
import { ArrowRight } from 'lucide-react';

interface SamplePromptsProps {
  onSelectPrompt: (prompt: string) => void;
  disabled?: boolean;
}

const SAMPLE_PROMPTS = [
  {
    title: 'Marrakech in Autumn',
    query:
      'Plan a 4-day trip from Madrid to Marrakech in October for two — a boutique riad, souks, gardens, and a local food tour.',
    emoji: '🧭',
    tag: 'Culture',
  },
  {
    title: 'Seoul Food & Design',
    query:
      "I'm traveling solo from Vancouver to Seoul for 6 days in May — modern design, street food markets, palaces, and easy day trips by train.",
    emoji: '🍜',
    tag: 'City',
  },
  {
    title: 'Cape Town & Winelands',
    query:
      "We're a couple flying from Amsterdam to Cape Town for 8 days in November — coastal hikes, wine country, and a relaxed mid-range stay.",
    emoji: '⛰️',
    tag: 'Coastal',
  },
  {
    title: 'Queenstown Road Trip',
    query:
      'Two friends flying from Auckland to Queenstown for 5 days in February — scenic road trip, day hikes, and small-town stays.',
    emoji: '🚗',
    tag: 'Road trip',
  },
];

export const SamplePrompts: React.FC<SamplePromptsProps> = ({ onSelectPrompt, disabled }) => {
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
        {SAMPLE_PROMPTS.map((sample) => (
          <button
            key={sample.title}
            type="button"
            disabled={disabled}
            onClick={() => onSelectPrompt(sample.query)}
            className="group flex flex-col overflow-hidden rounded-xl border border-line bg-cream text-left shadow-paper transition-all duration-300 hover:-translate-y-0.5 hover:border-terracotta/40 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <div className="relative h-28 w-full overflow-hidden bg-gradient-to-br from-terracotta/15 via-marigold/15 to-paper">
              <div className="flex h-full items-center justify-center text-4xl transition-transform duration-500 group-hover:scale-105">
                {sample.emoji}
              </div>

              <div className="absolute inset-0 bg-gradient-to-t from-ink/40 via-transparent to-transparent" />

              <span className="absolute left-3 top-3 rounded-full border border-cream/30 bg-ink/55 px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.18em] text-cream">
                {sample.tag}
              </span>
              <span className="absolute right-3 top-3 flex h-8 w-8 items-center justify-center rounded-sm border border-dashed border-cream/60 bg-ink/40 text-base">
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
                <span>Try this trip</span>
                <ArrowRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" />
              </div>
            </div>
          </button>
        ))}
      </div>
    </div>
  );
};

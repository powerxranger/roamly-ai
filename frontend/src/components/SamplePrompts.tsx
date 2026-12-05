import React from 'react';
import { ArrowRight } from 'lucide-react';

interface SamplePromptsProps {
  onSelectPrompt: (prompt: string) => void;
  disabled?: boolean;
}

const SAMPLE_PROMPTS = [
  {
    title: 'Rajasthan Heritage Trail',
    query: 'Plan a 7-day trip to Rajasthan from Delhi in November for two people, mid-range INR budget, interested in heritage hotels, forts, and local food. Prefer trains and road travel between Jaipur, Jodhpur, and Udaipur.',
    emoji: '🏰',
    tag: 'Heritage & Rail',
  },
  {
    title: 'Goa Weekend Escape',
    query: 'Plan a 4-day Goa weekend from Mumbai in December for a couple, boutique stay, beaches, seafood, and nightlife, with a budget of ₹40,000.',
    emoji: '🏖️',
    tag: 'Weekend',
  },
  {
    title: 'Japan Cherry Blossoms',
    query: 'Plan a 7-day trip to Tokyo and Kyoto from Delhi in late March for two people, mid-range budget, interested in food, temples, and cherry blossoms.',
    emoji: '🌸',
    tag: 'Culture & Food',
  },
  {
    title: 'Kerala Family Escape',
    query: 'Plan a 5-day Kerala trip from Bangalore in January for a family with two kids, mid-range budget, vegetarian food, a houseboat stay, and a relaxed pace.',
    emoji: '🛶',
    tag: 'Family & Nature',
  },
];

export const SamplePrompts: React.FC<SamplePromptsProps> = ({ onSelectPrompt, disabled }) => {
  return (
    <div className="w-full">
      <div className="mb-3 px-1">
        <div className="flex items-center gap-2 font-display text-lg font-semibold text-ink">
          <span className="h-1.5 w-1.5 rounded-full bg-marigold" />
          Postcards from somewhere new
        </div>
        <p className="mt-1 text-[11px] text-muted">
          Pick a starting point, then make it yours in the prompt.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {SAMPLE_PROMPTS.map((sample, idx) => (
          <button
            key={idx}
            type="button"
            disabled={disabled}
            onClick={() => onSelectPrompt(sample.query)}
            className="group relative flex flex-col rounded-xl border border-line bg-cream p-4 text-left shadow-paper transition-all duration-300 hover:-translate-y-0.5 hover:border-terracotta/40 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {/* Postage stamp */}
            <div className="absolute right-3 top-3 flex h-10 w-10 rotate-3 items-center justify-center rounded-sm border border-dashed border-terracotta/40 bg-paper text-lg">
              <span className="transition-transform group-hover:scale-110">
                {sample.emoji}
              </span>
            </div>

            <div className="text-[10px] font-semibold uppercase tracking-[0.18em] text-terracotta">
              {sample.tag}
            </div>

            <div className="mt-4 pr-10 font-display text-lg font-semibold leading-snug text-ink group-hover:text-terracotta">
              {sample.title}
            </div>

            <div className="mt-1.5 line-clamp-2 text-[11px] leading-relaxed text-muted">
              {sample.query}
            </div>

            <div className="mt-3 flex items-center gap-1 text-[11px] font-semibold text-terracotta">
              <span>Open postcard</span>
              <ArrowRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" />
            </div>
          </button>
        ))}
      </div>
    </div>
  );
};

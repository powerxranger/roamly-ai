import React, { useEffect, useState } from 'react';
import { ArrowRight } from 'lucide-react';
import { getDestinationImage } from '../api';

interface SamplePromptsProps {
  onSelectPrompt: (prompt: string) => void;
  disabled?: boolean;
}

const SAMPLE_PROMPTS = [
  {
    title: 'Paris Romantic Escape',
    query: 'Plan a 5-day romantic trip to Paris from New York in April for a couple, mid-range budget around $2,800, boutique hotel, cafés, museums, and a Seine evening cruise.',
    emoji: '🗼',
    tag: 'Romantic',
    imageQuery: 'Paris',
  },
  {
    title: 'Thailand Island Escape',
    query: 'Plan a 10-day Thailand trip from Sydney in February for two people, mid-range budget around $2,000, Bangkok, Phuket, and Koh Lanta, with beaches, street food, and island hopping.',
    emoji: '🏝️',
    tag: 'Coastal',
    imageQuery: 'Phuket',
  },
  {
    title: 'Japan Cherry Blossoms',
    query: 'Plan a 7-day trip to Tokyo and Kyoto from Singapore in late March for two people, mid-range budget, interested in food, temples, and cherry blossoms. Prefer trains between cities.',
    emoji: '🌸',
    tag: 'Spring',
    imageQuery: 'Kyoto',
  },
  {
    title: 'Rajasthan Heritage Trail',
    query: 'Plan a 7-day trip to Rajasthan from Delhi in November for two people, mid-range budget, interested in heritage hotels, forts, and local food. Prefer trains and road travel between Jaipur, Jodhpur, and Udaipur.',
    emoji: '🏰',
    tag: 'Heritage & Rail',
    imageQuery: 'Jaipur',
  },
];

export const SamplePrompts: React.FC<SamplePromptsProps> = ({ onSelectPrompt, disabled }) => {
  const [images, setImages] = useState<Record<string, string | null>>({});
  const [failed, setFailed] = useState<Record<string, boolean>>({});

  useEffect(() => {
    let cancelled = false;

    SAMPLE_PROMPTS.forEach((sample) => {
      getDestinationImage(sample.imageQuery).then((url) => {
        if (!cancelled) {
          setImages((prev) => ({ ...prev, [sample.imageQuery]: url }));
        }
      });
    });

    return () => {
      cancelled = true;
    };
  }, []);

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
        {SAMPLE_PROMPTS.map((sample) => {
          const image = images[sample.imageQuery];
          const showImage = Boolean(image) && !failed[sample.imageQuery];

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
                    src={image as string}
                    alt={sample.imageQuery}
                    loading="lazy"
                    referrerPolicy="no-referrer"
                    onError={() =>
                      setFailed((prev) => ({ ...prev, [sample.imageQuery]: true }))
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
                <h4 className="font-display text-lg font-semibold leading-snug text-ink group-hover:text-terracotta">
                  {sample.title}
                </h4>

                <p className="mt-1.5 line-clamp-2 text-[11px] leading-relaxed text-muted">
                  {sample.query}
                </p>

                <div className="mt-auto flex items-center gap-1 pt-3 text-[11px] font-semibold text-terracotta">
                  <span>Open postcard</span>
                  <ArrowRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" />
                </div>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
};

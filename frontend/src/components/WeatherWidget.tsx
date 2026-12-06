import React, { useState } from 'react';
import {
  CloudSun,
  CheckSquare,
  Square,
  Compass,
  Briefcase,
  ChevronDown,
  ChevronUp
} from 'lucide-react';
import { ParsedWeatherInfo } from '../types';
import { InlineMarkdown, MarkdownRenderer } from './MarkdownRenderer';

interface WeatherWidgetProps {
  weather: ParsedWeatherInfo;
  destination: string;
  printMode?: boolean;
}

export const WeatherWidget: React.FC<WeatherWidgetProps> = ({ weather, destination, printMode = false }) => {
  const [checkedItems, setCheckedItems] = useState<Record<number, boolean>>({});
  const [showRaw, setShowRaw] = useState(false);

  const toggleItem = (idx: number) => {
    setCheckedItems(prev => ({
      ...prev,
      [idx]: !prev[idx],
    }));
  };

  const completedCount = Object.values(checkedItems).filter(Boolean).length;
  const totalCount = weather.packingList.length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <span className="text-[11px] font-bold uppercase tracking-[0.18em] text-terracotta">
            Climate & preparation
          </span>
          <h3 className="break-words font-display text-2xl font-semibold tracking-tight text-ink">
            Weather forecast & packing checklist
          </h3>
        </div>

        {!printMode && (
          <button
            type="button"
            onClick={() => setShowRaw(!showRaw)}
            className="flex items-center gap-1 rounded-full border border-line bg-cream px-3 py-1.5 text-xs text-muted transition hover:border-terracotta/30 hover:text-ink"
          >
            <span>{showRaw ? 'Hide raw weather' : 'View full climate data'}</span>
            {showRaw ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-2">

        {/* Climate overview */}
        <div className="flex flex-col rounded-2xl border border-line bg-cream p-6 shadow-paper sm:p-8">
          <div>
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line pb-6">
              <div className="flex min-w-0 items-start gap-3">
                <div className="shrink-0 rounded-full border border-marigold/30 bg-marigold/10 p-3 text-[#8A5A00]">
                  <CloudSun className="h-6 w-6" />
                </div>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h4 className="break-words font-display text-lg font-semibold tracking-tight text-ink">
                      Seasonal climate outlook
                    </h4>
                    {weather.source && (
                      <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                        weather.source === 'openweather'
                          ? 'border-forest/25 bg-forest/10 text-forest'
                          : 'border-terracotta/20 bg-terracotta/10 text-terracotta'
                      }`}>
                        {weather.source === 'openweather' ? 'OpenWeather' : 'Live search'}
                      </span>
                    )}
                  </div>
                  <p className="break-words text-xs text-muted">
                    Live meteorological analysis for {destination}
                  </p>
                </div>
              </div>

              {weather.temperature && (
                <div className="w-full rounded-2xl border border-marigold/30 bg-marigold/10 px-4 py-2.5 sm:ml-auto sm:w-auto sm:text-right">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-[#8A5A00]">
                    Expected temp
                  </div>
                  <div className="break-anywhere text-base font-semibold text-[#8A5A00]">
                    {weather.temperature}
                  </div>
                </div>
              )}
            </div>

            <div className="space-y-4 py-6">
              {weather.currentConditions && (
                <div className="rounded-xl border border-line bg-paper p-4">
                  <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted">
                    Current atmospheric conditions
                  </div>
                  <p className="break-anywhere text-sm text-ink/90">
                    <InlineMarkdown content={weather.currentConditions} />
                  </p>
                </div>
              )}

              {weather.forecastSummary && (
                <div className="rounded-xl border border-line bg-paper p-4">
                  <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted">
                    Travel window guidance
                  </div>
                  <p className="break-anywhere text-xs leading-relaxed text-ink/90 sm:text-sm">
                    <InlineMarkdown content={weather.forecastSummary} />
                  </p>
                </div>
              )}
            </div>
          </div>

          <div className="flex items-start gap-2 border-t border-line pt-4 text-xs text-muted">
            <Compass className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
            <span className="break-anywhere">FastMCP weather stream connected via OpenWeather & Tavily</span>
          </div>
        </div>

        {/* Packing checklist */}
        <div className="flex flex-col rounded-2xl border border-line bg-cream p-6 shadow-paper sm:p-8">
          <div>
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line pb-6">
              <div className="flex min-w-0 items-start gap-3">
                <div className="shrink-0 rounded-full border border-terracotta/25 bg-terracotta/10 p-3 text-terracotta">
                  <Briefcase className="h-6 w-6" />
                </div>
                <div className="min-w-0">
                  <h4 className="break-words font-display text-lg font-semibold tracking-tight text-ink">
                    Smart packing checklist
                  </h4>
                  <p className="break-words text-xs text-muted">
                    {printMode ? 'Packing essentials for this trip' : 'Click items to track packed essentials'}
                  </p>
                </div>
              </div>

              {!printMode && (
                <div className="shrink-0 whitespace-nowrap rounded-full border border-line bg-paper px-3 py-1.5 text-xs font-semibold text-terracotta">
                  {completedCount}/{totalCount} packed
                </div>
              )}
            </div>

            <div className="space-y-2.5 py-6">
              {weather.packingList.map((item, idx) => {
                const isChecked = !!checkedItems[idx];
                const itemClass = `flex w-full items-start justify-between gap-3 rounded-xl border p-3.5 text-left ${
                  isChecked && !printMode
                    ? 'border-forest/30 bg-forest/10 text-forest line-through opacity-80'
                    : 'border-line bg-paper text-ink/90'
                }`;

                if (printMode) {
                  return (
                    <div key={idx} className={itemClass}>
                      <span className="min-w-0 break-anywhere text-xs font-medium sm:text-sm">{item}</span>
                      <Square aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-muted" />
                    </div>
                  );
                }

                return (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => toggleItem(idx)}
                    className={`${itemClass} transition-all duration-200 hover:border-terracotta/30`}
                  >
                    <span className="min-w-0 break-anywhere text-xs font-medium sm:text-sm">
                      {item}
                    </span>
                    <div className="mt-0.5 shrink-0">
                      {isChecked ? (
                        <CheckSquare className="h-4 w-4 text-forest" />
                      ) : (
                        <Square aria-hidden="true" className="h-4 w-4 text-muted" />
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="break-words border-t border-line pt-4 text-xs text-muted">
            Tailored dynamically to regional climate forecasts.
          </div>
        </div>

      </div>

      {!printMode && showRaw && weather.rawText && (
        <div className="rounded-2xl border border-line bg-paper p-6">
          <MarkdownRenderer content={weather.rawText} />
        </div>
      )}
    </div>
  );
};

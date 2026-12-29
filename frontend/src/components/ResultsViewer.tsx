import React, { useEffect, useState } from 'react';
import {
  Compass,
  Calendar,
  Gift,
  Hotel,
  CloudSun,
  ArrowRight,
  Route,
  Sliders,
  Languages,
  Wallet,
  ShieldAlert,
} from 'lucide-react';
import { ActiveTab, DestinationImage, TravelSuccessResponse } from '../types';
import { parseTripResponse } from '../utils/parser';
import { nightsFromPlan } from '../utils/bookingLinks';
import { createShareLink, listShareLinks } from '../api';
import { TripHeader } from './TripHeader';
import { TripOverview } from './TripOverview';
import { InlineMarkdown } from './MarkdownRenderer';
import { FlightBoard } from './FlightBoard';
import { HotelDeck } from './HotelDeck';
import { DailyTimeline } from './DailyTimeline';
import { WeatherWidget } from './WeatherWidget';
import { EssentialsPanel } from './EssentialsPanel';
import { ShareLinksDialog } from './ShareLinksDialog';
import { getPlanSectionAvailability } from '../utils/planSections';
import { stayCityNames } from '../utils/hotelStays';
import { transitQuickCard } from '../utils/quickCards';
import { buildShareUrl } from '../utils/share';

interface ResultsViewerProps {
  data: TravelSuccessResponse;
  query: string;
  baseQuery?: string;
  onSelectPrompt?: (prompt: string) => void;
  onPrint?: () => void;
  shareEnabled?: boolean;
  heroImage?: DestinationImage | null;
}

export const ResultsViewer: React.FC<ResultsViewerProps> = ({
  data,
  query,
  baseQuery,
  onSelectPrompt,
  onPrint,
  shareEnabled = true,
  heroImage,
}) => {
  const [activeTab, setActiveTab] = useState<ActiveTab>('overview');
  const [shareManagerOpen, setShareManagerOpen] = useState(false);
  const [hasShareLinks, setHasShareLinks] = useState(false);

  const parsedPlan = React.useMemo(() => parseTripResponse(query, data, baseQuery), [query, data, baseQuery]);
  const stayNights = React.useMemo(() => nightsFromPlan(parsedPlan), [parsedPlan]);
  const stayCities = React.useMemo(() => stayCityNames(parsedPlan.hotels), [parsedPlan.hotels]);
  const multiCityStays = stayCities.length > 1;
  const transitPreview = transitQuickCard(parsedPlan);
  const essentials = parsedPlan.essentials;
  const sections = React.useMemo(
    () => getPlanSectionAvailability(parsedPlan, data),
    [parsedPlan, data],
  );
  const hasEssentials = sections.essentials;

  const shareHandler = React.useMemo(() => {
    if (!shareEnabled || !data.thread_id || !data.plan) return undefined;
    const planSnapshot = data.plan;
    return async () => {
      const token = await createShareLink(data.thread_id, planSnapshot);
      setHasShareLinks(true);
      return buildShareUrl(token);
    };
  }, [shareEnabled, data.thread_id, data.plan]);

  useEffect(() => {
    if (!shareEnabled || !data.thread_id) return;
    let cancelled = false;
    listShareLinks(data.thread_id)
      .then((links) => {
        if (!cancelled && links.length > 0) {
          setHasShareLinks(true);
        }
      })
      .catch(() => {
        // Best effort: the Share button can still create a link.
      });
    return () => {
      cancelled = true;
    };
  }, [shareEnabled, data.thread_id]);

  const allTabs: { id: ActiveTab; label: string; icon: React.ReactNode }[] = [
    {
      id: 'overview',
      label: 'Trip Overview',
      icon: <Compass className="h-4 w-4" />,
    },
    {
      id: 'itinerary',
      label: 'Day-by-Day',
      icon: <Calendar className="h-4 w-4" />,
    },
    {
      id: 'essentials',
      label: 'Local Essentials',
      icon: <Languages className="h-4 w-4" />,
    },
    {
      id: 'flights',
      label: 'Transit & Flights',
      icon: <Route className="h-4 w-4" />,
    },
    {
      id: 'hotels',
      label: 'Stays',
      icon: <Hotel className="h-4 w-4" />,
    },
    {
      id: 'weather',
      label: 'Climate & Packing',
      icon: <CloudSun className="h-4 w-4" />,
    },
  ];
  // Hide tabs whose research agent returned nothing (for example Stays when
  // the trip needs no accommodation).
  const tabs = allTabs.filter((tab) => sections[tab.id]);
  const currentTab: ActiveTab = tabs.some((tab) => tab.id === activeTab)
    ? activeTab
    : 'overview';
  const highlightCount = [
    sections.itinerary,
    sections.flights,
    sections.hotels,
    sections.weather,
  ].filter(Boolean).length;
  const highlightGridClass =
    highlightCount >= 4
      ? 'sm:grid-cols-2 lg:grid-cols-4'
      : highlightCount === 3
        ? 'sm:grid-cols-2 lg:grid-cols-3'
        : highlightCount === 2
          ? 'sm:grid-cols-2'
          : 'sm:grid-cols-1';

  return (
    <div className="w-full space-y-5 print:hidden">
      <div className="print:hidden">
        <TripHeader
          plan={parsedPlan}
          onShare={shareHandler}
          onPrint={onPrint}
          onManageSharing={
            shareEnabled && data.thread_id && hasShareLinks
              ? () => setShareManagerOpen(true)
              : undefined
          }
          heroImage={heroImage}
        />
      </div>

      {/* Tabs */}
      <div className="overflow-x-auto scrollbar-none rounded-full border border-line bg-cream p-1.5 shadow-paper print:hidden">
        <nav
          role="tablist"
          aria-label="Trip plan sections"
          onKeyDown={(event) => {
            const currentIndex = tabs.findIndex((tab) => tab.id === currentTab);
            let nextIndex = currentIndex;
            if (event.key === 'ArrowRight') {
              nextIndex = (currentIndex + 1) % tabs.length;
            } else if (event.key === 'ArrowLeft') {
              nextIndex = (currentIndex - 1 + tabs.length) % tabs.length;
            } else if (event.key === 'Home') {
              nextIndex = 0;
            } else if (event.key === 'End') {
              nextIndex = tabs.length - 1;
            } else {
              return;
            }
            event.preventDefault();
            const next = tabs[nextIndex];
            setActiveTab(next.id);
            document.getElementById(`tab-${next.id}`)?.focus();
          }}
          className="flex min-w-max space-x-1.5"
        >
          {tabs.map((tab) => {
            const isActive = currentTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                id={`tab-${tab.id}`}
                aria-selected={isActive}
                aria-controls={`panel-${tab.id}`}
                tabIndex={isActive ? 0 : -1}
                onClick={() => setActiveTab(tab.id)}
                className={`flex items-center gap-2 rounded-full px-4 py-2.5 text-xs font-semibold transition-all duration-200 sm:text-sm ${
                  isActive
                    ? 'border border-terracotta bg-terracotta text-cream shadow-paper'
                    : 'border border-transparent text-muted hover:bg-paper hover:text-ink'
                }`}
              >
                {tab.icon}
                <span>{tab.label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      <div className="transition-all duration-300 print:hidden">
        <div
          role="tabpanel"
          id="panel-overview"
          aria-labelledby="tab-overview"
          tabIndex={0}
          hidden={currentTab !== 'overview'}
          className="space-y-5"
        >
            <TripOverview
              plan={parsedPlan}
              onOpenItinerary={
                sections.itinerary ? () => setActiveTab('itinerary') : undefined
              }
            />

            {/* Quick glimpse cards */}
            {highlightCount > 0 && (
            <div className="space-y-3">
              <div>
                <span className="text-[11px] font-bold uppercase tracking-[0.18em] text-terracotta">
                  Plan highlights
                </span>
                <h3 className="font-display text-xl font-semibold tracking-tight text-ink">
                  Explore each part of the trip
                </h3>
              </div>

              <div className={`grid grid-cols-1 gap-4 ${highlightGridClass}`}>

              {/* Itinerary */}
              {sections.itinerary && (
              <div
                role="button"
                tabIndex={0}
                onClick={() => setActiveTab('itinerary')}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    setActiveTab('itinerary');
                  }
                }}
                className="group flex cursor-pointer flex-col justify-between rounded-2xl border border-line bg-cream p-5 shadow-paper transition-all duration-200 hover:-translate-y-0.5 hover:border-terracotta/40"
              >
                <div>
                  <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 text-xs font-bold uppercase tracking-wider text-terracotta">
                    <span className="flex items-center gap-1.5">
                      <Calendar className="h-3.5 w-3.5" />
                      <span>Itinerary</span>
                    </span>
                    <span className="font-normal text-muted">{parsedPlan.durationLabel}</span>
                  </div>
                  <h4 className="break-words font-display text-lg font-semibold leading-snug text-ink transition-colors group-hover:text-terracotta">
                    {parsedPlan.itineraryDays[0]?.title || 'Day-by-Day Itinerary'}
                  </h4>
                  <p className="mt-1 line-clamp-3 break-anywhere text-sm leading-relaxed text-muted">
                    <InlineMarkdown content={parsedPlan.itineraryDays[0]?.morning || ''} />
                  </p>
                </div>
                <div className="mt-4 flex items-center justify-between border-t border-line pt-4 text-xs font-semibold text-terracotta transition-transform group-hover:translate-x-0.5">
                  <span>Explore schedule</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </div>
              </div>
              )}

              {/* Transit */}
              {sections.flights && (
              <div
                role="button"
                tabIndex={0}
                onClick={() => setActiveTab('flights')}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    setActiveTab('flights');
                  }
                }}
                className="group flex cursor-pointer flex-col justify-between rounded-2xl border border-line bg-cream p-5 shadow-paper transition-all duration-200 hover:-translate-y-0.5 hover:border-terracotta/40"
              >
                <div>
                  <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 text-xs font-bold uppercase tracking-wider text-inkblue">
                    <span className="flex items-center gap-1.5">
                      <Route className="h-3.5 w-3.5" />
                      <span>Getting there</span>
                    </span>
                    {(parsedPlan.flights.fareRange || parsedPlan.flights.trainOption?.fareRange) && (
                      <span className="font-semibold text-forest">
                        {parsedPlan.flights.fareRange || parsedPlan.flights.trainOption?.fareRange}
                      </span>
                    )}
                  </div>
                  <h4 className="break-words font-display text-lg font-semibold leading-snug text-ink transition-colors group-hover:text-terracotta">
                    {transitPreview.title}
                  </h4>
                  <p className="mt-1 line-clamp-3 break-anywhere text-sm leading-relaxed text-muted">
                    <InlineMarkdown content={transitPreview.body} />
                  </p>
                </div>
                <div className="mt-4 flex items-center justify-between border-t border-line pt-4 text-xs font-semibold text-terracotta transition-transform group-hover:translate-x-0.5">
                  <span>View transit details</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </div>
              </div>
              )}

              {/* Stays */}
              {sections.hotels && (
              <div
                role="button"
                tabIndex={0}
                onClick={() => setActiveTab('hotels')}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    setActiveTab('hotels');
                  }
                }}
                className="group flex cursor-pointer flex-col justify-between rounded-2xl border border-line bg-cream p-5 shadow-paper transition-all duration-200 hover:-translate-y-0.5 hover:border-terracotta/40"
              >
                <div>
                  <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 text-xs font-bold uppercase tracking-wider text-[#8A5A00]">
                    <span className="flex items-center gap-1.5">
                      <Hotel className="h-3.5 w-3.5" />
                      <span>Stays</span>
                    </span>
                    <span className="font-normal text-muted">
                      {multiCityStays
                        ? `${stayCities.length} ${stayCities.length === 1 ? 'stay' : 'stays'}`
                        : `${parsedPlan.hotels.length} options`}
                    </span>
                  </div>
                  <h4 className="break-words font-display text-lg font-semibold leading-snug text-ink transition-colors group-hover:text-terracotta">
                    {multiCityStays
                      ? stayCities.join(' → ')
                      : parsedPlan.hotels[0]?.name || 'Accommodations'}
                  </h4>
                  {multiCityStays ? (
                    <ul className="mt-1.5 space-y-0.5 text-xs leading-relaxed text-muted sm:text-sm">
                      {parsedPlan.hotels.slice(0, 3).map((hotel, index) => (
                        <li
                          key={`${hotel.city || ''}-${hotel.name}-${index}`}
                          className="flex min-w-0 items-baseline gap-1.5"
                        >
                          <span className="shrink-0 font-medium text-ink/80">
                            {hotel.city || 'Stay'}
                          </span>
                          <span className="shrink-0 text-muted/60">·</span>
                          <span className="min-w-0 truncate" title={hotel.name}>
                            {hotel.name}
                          </span>
                        </li>
                      ))}
                      {parsedPlan.hotels.length > 3 && (
                        <li className="text-[11px] text-muted">
                          +{parsedPlan.hotels.length - 3} more
                        </li>
                      )}
                    </ul>
                  ) : (
                    <p className="mt-1 line-clamp-3 break-anywhere text-sm leading-relaxed text-muted">
                      <InlineMarkdown
                        content={
                          parsedPlan.hotels[0]?.location || parsedPlan.hotels[0]?.description.slice(0, 120) || ''
                        }
                      />
                    </p>
                  )}
                </div>
                <div className="mt-4 flex items-center justify-between border-t border-line pt-4 text-xs font-semibold text-terracotta transition-transform group-hover:translate-x-0.5">
                  <span>Browse stays</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </div>
              </div>
              )}

              {/* Climate */}
              {sections.weather && (
              <div
                role="button"
                tabIndex={0}
                onClick={() => setActiveTab('weather')}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    setActiveTab('weather');
                  }
                }}
                className="group flex cursor-pointer flex-col justify-between rounded-2xl border border-line bg-cream p-5 shadow-paper transition-all duration-200 hover:-translate-y-0.5 hover:border-terracotta/40"
              >
                <div>
                  <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 text-xs font-bold uppercase tracking-wider text-[#8A5A00]">
                    <span className="flex items-center gap-1.5">
                      <CloudSun className="h-3.5 w-3.5" />
                      <span>Climate</span>
                    </span>
                    {parsedPlan.weather.temperature && (
                      <span className="font-semibold text-[#8A5A00]">{parsedPlan.weather.temperature}</span>
                    )}
                  </div>
                  <h4 className="break-words font-display text-lg font-semibold leading-snug text-ink transition-colors group-hover:text-terracotta">
                    {parsedPlan.weather.currentConditions || 'Weather & Packing'}
                  </h4>
                  <p className="mt-1 line-clamp-3 break-anywhere text-sm leading-relaxed text-muted">
                    <InlineMarkdown content={parsedPlan.weather.forecastSummary || `${parsedPlan.weather.packingList.length} essential items in packing list`} />
                  </p>
                </div>
                <div className="mt-4 flex items-center justify-between border-t border-line pt-4 text-xs font-semibold text-terracotta transition-transform group-hover:translate-x-0.5">
                  <span>Check packing list</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </div>
              </div>
              )}

              </div>
            </div>
            )}

            {/* Local essentials preview */}
            {hasEssentials && (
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
                  <button
                    type="button"
                    onClick={() => setActiveTab('essentials')}
                    className="flex items-center gap-1.5 rounded-full border border-terracotta/20 bg-terracotta/5 px-3.5 py-2 text-xs font-semibold text-terracotta transition hover:border-terracotta/40"
                  >
                    <span>Open local guide</span>
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </div>

                <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
                  {essentials.phrases.slice(0, 2).map((phrase, index) => (
                    <div
                      key={`${phrase.local}-${index}`}
                      className="rounded-xl border border-line bg-paper p-4"
                    >
                      <div className="text-[10px] font-bold uppercase tracking-wider text-muted">
                        Say it
                      </div>
                      <p className="mt-1 font-display text-lg font-semibold text-ink">
                        {phrase.local}
                      </p>
                      <p className="text-xs text-muted">
                        {phrase.english}
                        {phrase.pronunciation ? ` · ${phrase.pronunciation}` : ''}
                      </p>
                    </div>
                  ))}

                  {essentials.phrases.length === 0 && essentials.etiquette.length > 0 && (
                    <div className="rounded-xl border border-line bg-paper p-4">
                      <div className="text-[10px] font-bold uppercase tracking-wider text-muted">
                        Etiquette
                      </div>
                      <p className="mt-1 text-sm text-ink/90">{essentials.etiquette[0]}</p>
                    </div>
                  )}

                  {essentials.cash.dailyRange && (
                    <div className="rounded-xl border border-line bg-paper p-4">
                      <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-muted">
                        <Wallet className="h-3 w-3" />
                        <span>Daily cash</span>
                      </div>
                      <p className="mt-1 font-display text-lg font-semibold text-ink">
                        {essentials.cash.dailyRange}
                      </p>
                      {essentials.cash.currency && (
                        <p className="text-xs text-muted">{essentials.cash.currency}</p>
                      )}
                    </div>
                  )}

                  {essentials.emergency.length > 0 && (
                    <div className="rounded-xl border border-terracotta/20 bg-terracotta/5 p-4">
                      <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-terracotta">
                        <ShieldAlert className="h-3 w-3" />
                        <span>Emergency</span>
                      </div>
                      <p className="mt-1 font-display text-lg font-semibold text-ink">
                        {essentials.emergency[0].number}
                      </p>
                      <p className="text-xs text-muted">{essentials.emergency[0].label}</p>
                    </div>
                  )}

                  {essentials.souvenirs.length > 0 && (
                    <div className="rounded-xl border border-line bg-paper p-4 sm:col-span-2 lg:col-span-2">
                      <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-muted">
                        <Gift className="h-3 w-3" />
                        <span>Bring home</span>
                      </div>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {essentials.souvenirs.slice(0, 4).map((souvenir, index) => (
                          <span
                            key={`${souvenir.item}-${index}`}
                            className="inline-flex max-w-full rounded-full border border-line bg-cream px-2.5 py-1 text-xs font-medium text-ink/90"
                          >
                            <span className="break-anywhere">{souvenir.item}</span>
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Tips */}
            {parsedPlan.recommendations && parsedPlan.recommendations.length > 0 && (
              <div className="space-y-4 rounded-2xl border border-line bg-cream p-6 shadow-paper">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
                  <Compass className="h-4 w-4" />
                  <span>Travel notes</span>
                </div>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {parsedPlan.recommendations.map((rec, i) => (
                    <div
                      key={i}
                      className="flex items-start gap-2.5 rounded-xl border border-line bg-paper p-3.5 text-sm leading-relaxed text-ink/90"
                    >
                      <span className="mt-1.5 h-1.5 w-1.5 flex-shrink-0 rounded-full bg-marigold" />
                      <span className="break-anywhere"><InlineMarkdown content={rec} /></span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Suggested next steps */}
            {onSelectPrompt && parsedPlan.followupSuggestions && parsedPlan.followupSuggestions.length > 0 && (
              <div className="space-y-3 rounded-2xl border border-line bg-cream p-6 shadow-paper">
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
                  <Sliders className="h-4 w-4" />
                  <span>Suggested next steps</span>
                </div>
                <p className="text-xs text-muted">
                  Click a suggestion to explore local spots or adjust your schedule.
                </p>
                <div className="flex flex-wrap gap-2 pt-1">
                  {parsedPlan.followupSuggestions.map((suggestion, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => onSelectPrompt?.(suggestion)}
                      className="group flex cursor-pointer items-start gap-2 rounded-xl border border-terracotta/20 bg-terracotta/5 px-3.5 py-2 text-left text-sm font-medium text-ink transition-all hover:border-terracotta/40 hover:text-terracotta"
                    >
                      <span className="break-anywhere">{suggestion}</span>
                      <ArrowRight className="mt-0.5 h-3 w-3 shrink-0 text-terracotta opacity-60 transition-all group-hover:translate-x-0.5 group-hover:opacity-100" />
                    </button>
                  ))}
                </div>
              </div>
            )}
        </div>

        <div
          role="tabpanel"
          id="panel-itinerary"
          aria-labelledby="tab-itinerary"
          tabIndex={0}
          hidden={currentTab !== 'itinerary'}
        >
          <DailyTimeline
            days={parsedPlan.itineraryDays}
            rawText={data.itinerary}
          />
        </div>

        <div
          role="tabpanel"
          id="panel-essentials"
          aria-labelledby="tab-essentials"
          tabIndex={0}
          hidden={currentTab !== 'essentials'}
        >
          <EssentialsPanel
            essentials={parsedPlan.essentials}
            destination={parsedPlan.destinationTitle}
          />
        </div>

        <div
          role="tabpanel"
          id="panel-flights"
          aria-labelledby="tab-flights"
          tabIndex={0}
          hidden={currentTab !== 'flights'}
        >
          <FlightBoard
            flights={parsedPlan.flights}
            destination={parsedPlan.destinationTitle}
            travelDates={parsedPlan.travelDates}
            travelStartDate={parsedPlan.travelStartDate}
            travelEndDate={parsedPlan.travelEndDate}
            travelerCount={parsedPlan.travelerCount}
            oneWay={parsedPlan.oneWay}
          />
        </div>

        <div
          role="tabpanel"
          id="panel-hotels"
          aria-labelledby="tab-hotels"
          tabIndex={0}
          hidden={currentTab !== 'hotels'}
        >
          <HotelDeck
            hotels={parsedPlan.hotels}
            destination={parsedPlan.destinationTitle}
            travelDates={parsedPlan.travelDates}
            travelStartDate={parsedPlan.travelStartDate}
            travelEndDate={parsedPlan.travelEndDate}
            nights={stayNights}
            travelerCount={parsedPlan.travelerCount}
            stayChoice={parsedPlan.stayChoice}
          />
        </div>

        <div
          role="tabpanel"
          id="panel-weather"
          aria-labelledby="tab-weather"
          tabIndex={0}
          hidden={currentTab !== 'weather'}
        >
          <WeatherWidget
            weather={parsedPlan.weather}
            destination={parsedPlan.destinationTitle}
          />
        </div>
      </div>

      {shareEnabled && data.thread_id && (
        <ShareLinksDialog
          isOpen={shareManagerOpen}
          onClose={() => setShareManagerOpen(false)}
          threadId={data.thread_id}
          destination={parsedPlan.destinationTitle}
          onLinksChange={setHasShareLinks}
        />
      )}
    </div>
  );
};

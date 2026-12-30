import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Compass,
  Calendar,
  Hotel,
  CloudSun,
  ArrowRight,
  Route,
  Sliders,
  Languages,
  ChevronLeft,
  ChevronRight,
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
import { LocalEssentialsPreview } from './LocalEssentialsPreview';
import { ShareLinksDialog } from './ShareLinksDialog';
import { getPlanSectionAvailability } from '../utils/planSections';
import { stayCityNames } from '../utils/hotelStays';
import { compactFareLabel, transitQuickCard } from '../utils/quickCards';
import { buildShareUrl } from '../utils/share';

interface ResultsViewerProps {
  data: TravelSuccessResponse;
  query: string;
  baseQuery?: string;
  onSelectPrompt?: (prompt: string) => void;
  onPrint?: () => void;
  shareEnabled?: boolean;
  heroImage?: DestinationImage | null;
  heroImageLoading?: boolean;
  tabsStickyClassName?: string;
}

export const ResultsViewer: React.FC<ResultsViewerProps> = ({
  data,
  query,
  baseQuery,
  onSelectPrompt,
  onPrint,
  shareEnabled = true,
  heroImage,
  heroImageLoading = false,
  tabsStickyClassName = 'top-2',
}) => {
  const [activeTab, setActiveTab] = useState<ActiveTab>('overview');
  const [shareManagerOpen, setShareManagerOpen] = useState(false);
  const [hasShareLinks, setHasShareLinks] = useState(false);
  const [tabScroll, setTabScroll] = useState({ left: false, right: false });
  const tabScrollRef = useRef<HTMLDivElement>(null);
  const tabsBarRef = useRef<HTMLDivElement>(null);
  const tabPanelsRef = useRef<HTMLDivElement>(null);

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

  const updateTabScroll = useCallback(() => {
    const el = tabScrollRef.current;
    if (!el) return;
    const max = el.scrollWidth - el.clientWidth;
    const next = {
      left: el.scrollLeft > 4,
      right: max > 4 && el.scrollLeft < max - 4,
    };
    setTabScroll((prev) =>
      prev.left === next.left && prev.right === next.right ? prev : next
    );
  }, []);

  useEffect(() => {
    updateTabScroll();
    const el = tabScrollRef.current;
    if (!el) return;
    el.addEventListener('scroll', updateTabScroll, { passive: true });
    window.addEventListener('resize', updateTabScroll);
    const observer =
      typeof ResizeObserver !== 'undefined' ? new ResizeObserver(updateTabScroll) : null;
    observer?.observe(el);
    return () => {
      el.removeEventListener('scroll', updateTabScroll);
      window.removeEventListener('resize', updateTabScroll);
      observer?.disconnect();
    };
  }, [updateTabScroll]);

  const openTab = (nextTab: ActiveTab) => {
    setActiveTab(nextTab);
    const revealContentStart = () => {
      const panel = tabPanelsRef.current;
      const tabsBar = tabsBarRef.current;
      if (!panel || !tabsBar) return;
      const stickyTop = Number.parseFloat(window.getComputedStyle(tabsBar).top);
      const tabsHeight = tabsBar.getBoundingClientRect().height;
      const panelRect = panel.getBoundingClientRect();
      if (!Number.isFinite(stickyTop) || !tabsHeight || !panelRect.height) return;
      const contentStart = stickyTop + tabsHeight + 12;
      if (panelRect.top >= contentStart) return;
      window.scrollTo?.({
        top: Math.max(0, window.scrollY + panelRect.top - contentStart),
        behavior: 'smooth',
      });
    };
    if (typeof window.requestAnimationFrame === 'function') {
      window.requestAnimationFrame(revealContentStart);
    } else {
      window.setTimeout(revealContentStart, 0);
    }
  };

  const scrollTabs = (direction: -1 | 1) => {
    const container = tabScrollRef.current;
    if (!container) return;
    const delta = Math.max(180, Math.round(container.clientWidth * 0.65));
    container.scrollBy?.({ left: delta * direction, behavior: 'smooth' });
  };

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
    {
      id: 'essentials',
      label: 'Local Essentials',
      icon: <Languages className="h-4 w-4" />,
    },
  ];
  // Hide tabs whose research agent returned nothing (for example Stays when
  // the trip needs no accommodation).
  const tabs = allTabs.filter((tab) => sections[tab.id]);
  const currentTab: ActiveTab = tabs.some((tab) => tab.id === activeTab)
    ? activeTab
    : 'overview';
  useEffect(() => {
    const container = tabScrollRef.current;
    const tab = document.getElementById(`tab-${currentTab}`);
    if (!container || !tab) return;
    const centerActiveTab = () => {
      const containerRect = container.getBoundingClientRect();
      const tabRect = tab.getBoundingClientRect();
      if (!containerRect.width || !tabRect.width) return;
      const target =
        container.scrollLeft +
        (tabRect.left - containerRect.left) -
        (container.clientWidth - tabRect.width) / 2;
      container.scrollTo?.({ left: Math.max(0, target), behavior: 'smooth' });
    };
    const frameId =
      typeof window.requestAnimationFrame === 'function'
        ? window.requestAnimationFrame(centerActiveTab)
        : window.setTimeout(centerActiveTab, 0);
    return () => {
      if (typeof window.cancelAnimationFrame === 'function') {
        window.cancelAnimationFrame(frameId);
      } else {
        window.clearTimeout(frameId);
      }
    };
  }, [currentTab]);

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
          heroImageLoading={heroImageLoading}
        />
      </div>

      {/* Tabs */}
      <div ref={tabsBarRef} className={`sticky ${tabsStickyClassName} z-30 print:hidden`}>
        <div className="flex items-center gap-1.5">
          {tabScroll.left && (
            <button
              type="button"
              onClick={() => scrollTabs(-1)}
              aria-label="Scroll tabs left"
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line bg-cream text-ink shadow-paper transition hover:border-terracotta/40 hover:text-terracotta"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
          )}
          <div className="relative min-w-0 flex-1">
            <div
              ref={tabScrollRef}
              onScroll={updateTabScroll}
              className="overflow-x-auto scrollbar-none rounded-full border border-line bg-cream p-1.5 shadow-paper"
            >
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
                openTab(next.id);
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
                    onClick={() => openTab(tab.id)}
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
            {tabScroll.left && (
              <div className="pointer-events-none absolute inset-y-0 left-0 w-10 rounded-l-full bg-gradient-to-r from-cream via-cream/90 to-transparent" />
            )}
            {tabScroll.right && (
              <div className="pointer-events-none absolute inset-y-0 right-0 w-10 rounded-r-full bg-gradient-to-l from-cream via-cream/90 to-transparent" />
            )}
          </div>
          {tabScroll.right && (
            <button
              type="button"
              onClick={() => scrollTabs(1)}
              aria-label="Scroll tabs right"
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line bg-cream text-ink shadow-paper transition hover:border-terracotta/40 hover:text-terracotta"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      <div ref={tabPanelsRef} className="transition-all duration-300 print:hidden">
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
                sections.itinerary ? () => openTab('itinerary') : undefined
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
                onClick={() => openTab('itinerary')}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    openTab('itinerary');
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
                    <InlineMarkdown
                      content={
                        parsedPlan.itineraryDays[0]?.morning ||
                        parsedPlan.itineraryDays[0]?.afternoon ||
                        parsedPlan.itineraryDays[0]?.evening ||
                        ''
                      }
                    />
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
                onClick={() => openTab('flights')}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    openTab('flights');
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
                      <span
                        className="max-w-[65%] text-right font-semibold text-forest"
                        title={parsedPlan.flights.fareRange || parsedPlan.flights.trainOption?.fareRange}
                      >
                        {compactFareLabel(
                          parsedPlan.flights.fareRange || parsedPlan.flights.trainOption?.fareRange
                        )}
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
                onClick={() => openTab('hotels')}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    openTab('hotels');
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
                onClick={() => openTab('weather')}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    openTab('weather');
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
              <LocalEssentialsPreview
                essentials={essentials}
                onOpen={() => openTab('essentials')}
              />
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

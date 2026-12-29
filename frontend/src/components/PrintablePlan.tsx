import React from 'react';
import {
  ArrowRight,
  Calendar,
  CloudSun,
  Compass,
  Hotel,
  Moon,
  Route,
  Sun,
  Sunrise,
} from 'lucide-react';
import { ParsedTripPlan, TravelSuccessResponse } from '../types';
import { nightsFromPlan } from '../utils/bookingLinks';
import { useDestinationImage } from '../hooks/useDestinationImage';
import { InlineMarkdown, MarkdownRenderer } from './MarkdownRenderer';
import { TripHeader } from './TripHeader';
import { TripOverview } from './TripOverview';
import { FlightBoard } from './FlightBoard';
import { HotelDeck } from './HotelDeck';
import { WeatherWidget } from './WeatherWidget';
import { EssentialsPanel } from './EssentialsPanel';
import { getPlanSectionAvailability } from '../utils/planSections';
import { stayCityNames } from '../utils/hotelStays';
import { transitQuickCard } from '../utils/quickCards';

interface PrintablePlanProps {
  plan: ParsedTripPlan;
  data: TravelSuccessResponse;
}

const quickCard = (
  label: React.ReactNode,
  aside: React.ReactNode,
  title: string,
  body?: React.ReactNode,
  action?: string
) => (
  <div className="print-avoid flex flex-col justify-between rounded-2xl border border-line bg-cream p-5 shadow-paper">
    <div>
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 text-xs font-bold uppercase tracking-wider text-terracotta">
        <span className="flex items-center gap-1.5">{label}</span>
        {aside && <span className="font-normal text-muted">{aside}</span>}
      </div>
      <h3 className="break-words font-display text-lg font-semibold leading-snug text-ink">{title}</h3>
      {body && (
        typeof body === 'string' ? (
          <p className="mt-1 line-clamp-3 break-anywhere text-xs leading-relaxed text-muted print:line-clamp-none">
            <InlineMarkdown content={body} />
          </p>
        ) : (
          body
        )
      )}
    </div>
    {action && (
      <div className="mt-4 flex items-center justify-between border-t border-line pt-4 text-xs font-semibold text-terracotta">
        <span>{action}</span>
        <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
      </div>
    )}
  </div>
);

export const PrintablePlan: React.FC<PrintablePlanProps> = ({ plan, data }) => {
  const generated = new Date().toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  });

  const firstDay = plan.itineraryDays[0];
  const stayNights = nightsFromPlan(plan);
  const stayCities = stayCityNames(plan.hotels);
  const multiCityStays = stayCities.length > 1;
  const transitPreview = transitQuickCard(plan);
  const heroImage = useDestinationImage(plan.destinationTitle);
  const sections = getPlanSectionAvailability(plan, data);
  const hasQuickCards =
    sections.itinerary || sections.flights || sections.hotels || sections.weather;

  return (
    <article className="print-only text-ink">
      <TripHeader plan={plan} heroImage={heroImage} />

      <div className="mt-5">
        <TripOverview plan={plan} printMode />
      </div>

      {hasQuickCards && (
      <section className="mt-5">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 print:grid-cols-2">
          {sections.itinerary && quickCard(
            <>
              <Calendar className="h-3.5 w-3.5" />
              <span>Itinerary</span>
            </>,
            plan.durationLabel,
            firstDay?.title || 'Day-by-Day Itinerary',
            firstDay?.morning || '',
            'Explore schedule'
          )}
          {sections.flights && quickCard(
            <>
              <Route className="h-3.5 w-3.5" />
              <span>Getting there</span>
            </>,
            plan.flights.fareRange || plan.flights.trainOption?.fareRange,
            transitPreview.title,
            transitPreview.body,
            'View transit details'
          )}
          {sections.hotels && quickCard(
            <>
              <Hotel className="h-3.5 w-3.5" />
              <span>Stays</span>
            </>,
            `${multiCityStays ? stayCities.length : plan.hotels.length} ${multiCityStays ? (stayCities.length === 1 ? 'stay' : 'stays') : 'options'}`,
            multiCityStays ? stayCities.join(' → ') : plan.hotels[0]?.name || 'Accommodations',
            multiCityStays ? (
              <ul className="mt-1 space-y-0.5 text-xs leading-relaxed text-muted">
                {plan.hotels.slice(0, 3).map((hotel, index) => (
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
                {plan.hotels.length > 3 && (
                  <li className="text-[11px] text-muted">
                    +{plan.hotels.length - 3} more
                  </li>
                )}
              </ul>
            ) : (
              plan.hotels[0]?.location || plan.hotels[0]?.description.slice(0, 120) || ''
            ),
            'Browse stays'
          )}
          {sections.weather && quickCard(
            <>
              <CloudSun className="h-3.5 w-3.5" />
              <span>Climate</span>
            </>,
            plan.weather.temperature,
            plan.weather.currentConditions || 'Weather & Packing',
            plan.weather.forecastSummary ||
              `${plan.weather.packingList.length} essential items in packing list`,
            'Check packing list'
          )}
        </div>
      </section>
      )}

      {sections.itinerary && (
      <section className="mt-7">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <span className="text-[11px] font-bold uppercase tracking-[0.18em] text-terracotta">
              Day-by-day journey
            </span>
            <h2 className="font-display text-2xl font-semibold tracking-tight text-ink">
              Daily itinerary
            </h2>
          </div>
        </div>

        <div className="mt-4 space-y-4">
          {plan.itineraryDays.map((day) => {
            const slotCount = [day.morning, day.afternoon, day.evening].filter(Boolean).length;
            const slotGridClass =
              slotCount >= 3
                ? 'print:grid-cols-3'
                : slotCount === 2
                  ? 'print:grid-cols-2'
                  : 'print:grid-cols-1';

            return (
            <div
              key={day.dayNumber}
              className="print-avoid relative overflow-hidden rounded-2xl border border-line bg-cream p-6 shadow-paper"
            >
              <div className="border-b border-line pb-4">
                <div className="mb-1 flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
                  <span>Day {day.dayNumber} schedule</span>
                </div>
                <h3 className="break-words font-display text-xl font-semibold tracking-tight text-ink">
                  {day.title}
                </h3>

                {day.highlights && day.highlights.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {day.highlights.map((highlight, index) => (
                      <span
                        key={`${highlight}-${index}`}
                        className="inline-flex max-w-full items-start gap-1.5 rounded-lg border border-terracotta/20 bg-terracotta/5 px-3 py-1.5 text-xs font-medium leading-snug text-terracotta"
                      >
                        <Compass aria-hidden="true" className="mt-0.5 h-3 w-3 shrink-0 text-terracotta" />
                        <span className="break-anywhere">{highlight}</span>
                      </span>
                    ))}
                  </div>
                )}
              </div>

              {slotCount > 0 && (
                <div className={`grid grid-cols-1 gap-4 pt-4 ${slotGridClass}`}>
                  {day.morning && (
                  <div className="flex min-w-0 flex-col rounded-xl border border-line bg-paper p-5">
                    <div>
                      <div className="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#8A5A00]">
                        <Sunrise aria-hidden="true" className="h-4 w-4 shrink-0" />
                        <span>Morning</span>
                      </div>
                      <div className="break-anywhere text-xs leading-relaxed text-ink/90 sm:text-sm">
                        <InlineMarkdown content={day.morning} />
                      </div>
                    </div>
                  </div>
                )}
                {day.afternoon && (
                  <div className="flex min-w-0 flex-col rounded-xl border border-line bg-paper p-5">
                    <div>
                      <div className="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-terracotta">
                        <Sun aria-hidden="true" className="h-4 w-4 shrink-0" />
                        <span>Afternoon</span>
                      </div>
                      <div className="break-anywhere text-xs leading-relaxed text-ink/90 sm:text-sm">
                        <InlineMarkdown content={day.afternoon} />
                      </div>
                    </div>
                  </div>
                )}
                {day.evening && (
                  <div className="flex min-w-0 flex-col rounded-xl border border-line bg-paper p-5">
                    <div>
                      <div className="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-inkblue">
                        <Moon aria-hidden="true" className="h-4 w-4 shrink-0" />
                        <span>Evening & dinner</span>
                      </div>
                      <div className="break-anywhere text-xs leading-relaxed text-ink/90 sm:text-sm">
                        <InlineMarkdown content={day.evening} />
                      </div>
                    </div>
                  </div>
                )}
                </div>
              )}


            </div>
            );
          })}

          {plan.itineraryDays.length === 0 && data.itinerary?.trim() && (
            <div className="rounded-2xl border border-line bg-cream p-5">
              <MarkdownRenderer content={data.itinerary} />
            </div>
          )}
          {plan.itineraryDays.length === 0 && !data.itinerary?.trim() && (
            <p className="text-sm text-muted">Itinerary details were not available.</p>
          )}
        </div>
      </section>
      )}

      {sections.flights && (
      <section className="mt-7">
        <FlightBoard
          flights={plan.flights}
          destination={plan.destinationTitle}
          travelDates={plan.travelDates}
          travelStartDate={plan.travelStartDate}
          travelEndDate={plan.travelEndDate}
          travelerCount={plan.travelerCount}
          oneWay={plan.oneWay}
          printMode
        />
      </section>
      )}

      {sections.hotels && (
      <section className="mt-7">
        <HotelDeck
          hotels={plan.hotels}
          destination={plan.destinationTitle}
          travelDates={plan.travelDates}
          travelStartDate={plan.travelStartDate}
          travelEndDate={plan.travelEndDate}
          nights={stayNights}
          travelerCount={plan.travelerCount}
          stayChoice={plan.stayChoice}
        />
      </section>
      )}

      {sections.weather && (
      <section className="mt-7">
        <WeatherWidget
          weather={plan.weather}
          destination={plan.destinationTitle}
          printMode
        />
      </section>
      )}

      {sections.essentials && (
        <section className="print-avoid mt-7">
          <EssentialsPanel
            essentials={plan.essentials}
            destination={plan.destinationTitle}
            printMode
          />
        </section>
      )}

      {plan.recommendations.length > 0 && (
        <section className="print-avoid mt-7">
          <div className="space-y-4 rounded-2xl border border-line bg-cream p-6 shadow-paper">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
              <Compass aria-hidden="true" className="h-4 w-4" />
              <span>Travel notes</span>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 print:grid-cols-2">
              {plan.recommendations.map((recommendation, index) => (
                <div
                  key={`${recommendation}-${index}`}
                  className="flex items-start gap-2.5 rounded-xl border border-line bg-paper p-3.5 text-xs leading-relaxed text-ink/90"
                >
                  <span className="mt-1.5 h-1.5 w-1.5 flex-shrink-0 rounded-full bg-marigold" />
                  <span className="break-anywhere"><InlineMarkdown content={recommendation} /></span>
                </div>
              ))}
            </div>
          </div>
        </section>
      )}

      <footer className="mt-8 break-words border-t border-line pt-3 font-mono text-[10px] text-muted">
        Roamly · {plan.destinationTitle}
        {plan.durationLabel ? ` · ${plan.durationLabel}` : ''} · Generated {generated}
      </footer>
    </article>
  );
};

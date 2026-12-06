import React from 'react';
import { ParsedTripPlan } from '../types';

interface PrintablePlanProps {
  plan: ParsedTripPlan;
}

const list = (items?: string[]) =>
  (items || []).map((item) => item.trim()).filter(Boolean).join(' · ');

export const PrintablePlan: React.FC<PrintablePlanProps> = ({ plan }) => {
  const generated = new Date().toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  });

  return (
    <article className="print-only text-ink">
      <header className="print-avoid border-b border-line pb-4">
        <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-terracotta">
          Roamly · Travel plan
        </p>
        <h1 className="mt-1 font-display text-3xl font-semibold leading-tight">
          {plan.origin ? `${plan.origin} to ` : ''}
          {plan.destinationTitle}
        </h1>
        {(plan.durationLabel || plan.estimatedBudget) && (
          <p className="mt-2 text-sm text-muted">
            {[plan.durationLabel, plan.estimatedBudget].filter(Boolean).join(' · ')}
          </p>
        )}
        {plan.overviewSummary && (
          <p className="mt-3 text-sm leading-relaxed text-ink/90">{plan.overviewSummary}</p>
        )}
      </header>

      <section className="print-avoid mt-6">
        <h2 className="font-display text-xl font-semibold">Day-by-day itinerary</h2>
        <div className="mt-3 space-y-3">
          {plan.itineraryDays.map((day) => (
            <div key={day.dayNumber} className="print-avoid rounded-lg border border-line p-4">
              <h3 className="font-display text-base font-semibold">
                Day {day.dayNumber}: {day.title}
              </h3>
              {day.highlights && day.highlights.length > 0 && (
                <p className="mt-1 text-xs text-terracotta">{list(day.highlights)}</p>
              )}
              <div className="mt-3 space-y-2 text-sm leading-relaxed">
                {day.morning && (
                  <p>
                    <strong>Morning:</strong> {day.morning}
                  </p>
                )}
                {day.afternoon && (
                  <p>
                    <strong>Afternoon:</strong> {day.afternoon}
                  </p>
                )}
                {day.evening && (
                  <p>
                    <strong>Evening:</strong> {day.evening}
                  </p>
                )}
                {!day.morning && !day.afternoon && !day.evening && day.rawText && (
                  <p className="whitespace-pre-line">{day.rawText}</p>
                )}
              </div>
            </div>
          ))}
          {plan.itineraryDays.length === 0 && (
            <p className="text-sm text-muted">Itinerary details were not available.</p>
          )}
        </div>
      </section>

      <section className="print-avoid mt-6">
        <h2 className="font-display text-xl font-semibold">Transit</h2>
        <div className="mt-3 rounded-lg border border-line p-4 text-sm leading-relaxed">
          <p className="font-semibold">{plan.flights.primaryMode || 'Transit'}</p>
          {plan.flights.modeRecommendation && <p>{plan.flights.modeRecommendation}</p>}
         {(plan.flights.duration || plan.flights.fareRange) && (
            <p className="text-muted">
              {[plan.flights.duration, plan.flights.fareRange].filter(Boolean).join(' · ')}
            </p>
          )}
          {list(plan.flights.airlines) && <p>Airlines: {list(plan.flights.airlines)}</p>}
          {list(plan.flights.airports) && <p>Airports: {list(plan.flights.airports)}</p>}
          {plan.flights.trainOption && (
            <p>
              Train: {plan.flights.trainOption.mode}
              {plan.flights.trainOption.duration ? ` · ${plan.flights.trainOption.duration}` : ''}
              {plan.flights.trainOption.fareRange ? ` · ${plan.flights.trainOption.fareRange}` : ''}
            </p>
          )}
          {plan.flights.roadOption && (
            <p>
              Road: {plan.flights.roadOption.mode}
              {plan.flights.roadOption.duration ? ` · ${plan.flights.roadOption.duration}` : ''}
              {plan.flights.roadOption.fareRange ? ` · ${plan.flights.roadOption.fareRange}` : ''}
            </p>
          )}
          {plan.flights.seasonTips && <p className="text-muted">{plan.flights.seasonTips}</p>}
        </div>
      </section>

      <section className="print-avoid mt-6">
        <h2 className="font-display text-xl font-semibold">Stays</h2>
        <div className="mt-3 space-y-3">
          {plan.hotels.map((hotel) => (
            <div key={`${hotel.name}-${hotel.tier}`} className="print-avoid rounded-lg border border-line p-4">
              <div className="flex items-baseline justify-between gap-3">
                <h3 className="font-display text-base font-semibold">{hotel.name}</h3>
                <span className="text-xs uppercase tracking-wide text-terracotta">{hotel.tier}</span>
              </div>
              <p className="mt-1 text-xs text-muted">
                {[hotel.location, hotel.priceRange].filter(Boolean).join(' · ')}
              </p>
              {hotel.description && <p className="mt-2 text-sm leading-relaxed">{hotel.description}</p>}
              {list(hotel.amenities) && <p className="mt-1 text-xs text-muted">{list(hotel.amenities)}</p>}
            </div>
          ))}
          {plan.hotels.length === 0 && <p className="text-sm text-muted">Stay options were not available.</p>}
        </div>
      </section>

      <section className="print-avoid mt-6">
        <h2 className="font-display text-xl font-semibold">Climate &amp; packing</h2>
        <div className="mt-3 rounded-lg border border-line p-4 text-sm leading-relaxed">
          {plan.weather.currentConditions && (
            <p>
              <strong>{plan.weather.currentConditions}</strong>
              {plan.weather.temperature ? ` · ${plan.weather.temperature}` : ''}
            </p>
          )}
          {plan.weather.forecastSummary && <p>{plan.weather.forecastSummary}</p>}
          {plan.weather.packingList.length > 0 && (
            <div className="mt-2">
              <p className="font-semibold">Packing list</p>
              <ul className="mt-1 list-disc pl-5">
                {plan.weather.packingList.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </section>

      {plan.recommendations.length > 0 && (
        <section className="print-avoid mt-6">
          <h2 className="font-display text-xl font-semibold">Travel notes</h2>
          <ul className="mt-3 list-disc space-y-1 pl-5 text-sm leading-relaxed">
            {plan.recommendations.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </section>
      )}

      <footer className="mt-8 border-t border-line pt-3 font-mono text-[10px] text-muted">
        Generated by Roamly · {generated}
      </footer>
    </article>
  );
};

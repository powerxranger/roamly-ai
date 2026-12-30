import React, { useState } from 'react';
import {
  Plane,
  Clock,
  AlertCircle,
  ChevronDown,
  ChevronUp,
  Bus,
  Car,
  Train,
  Route,
  Compass,
  Ticket,
  ArrowUpRight
} from 'lucide-react';
import { ParsedFlightInfo } from '../types';
import { buildFlightLinksForPlan } from '../utils/bookingLinks';
import { canonicalTransitMode, formatTransitMode } from '../utils/transitMode';
import { cleanPlaceLabel } from '../utils/format';
import { InlineMarkdown, MarkdownRenderer } from './MarkdownRenderer';

interface FlightBoardProps {
  flights: ParsedFlightInfo;
  destination: string;
  travelDates?: string;
  travelStartDate?: string;
  travelEndDate?: string;
  travelerCount?: number;
  oneWay?: boolean;
  printMode?: boolean;
}

export const FlightBoard: React.FC<FlightBoardProps> = ({
  flights,
  destination,
  travelDates,
  travelStartDate,
  travelEndDate,
  travelerCount,
  oneWay,
  printMode = false,
}) => {
  const [showRaw, setShowRaw] = useState(false);

  const bookingLinks = React.useMemo(
    () =>
      buildFlightLinksForPlan(flights, {
        origin: flights.origin,
        destinationTitle: destination,
        travelDates,
        travelStartDate,
        travelEndDate,
        travelerCount,
        oneWay,
      }),
    [flights, destination, travelDates, travelStartDate, travelEndDate, travelerCount, oneWay]
  );

  const primaryMode = flights.primaryMode || '';
  const originDisplay = cleanPlaceLabel(flights.origin || '');
  const destinationDisplay = cleanPlaceLabel(flights.destination || destination);
  const mode = canonicalTransitMode(primaryMode);
  const isFlightPrimary = mode === 'flight';
  const isTrainPrimary = mode === 'train';
  const isRoadPrimary = mode === 'road';
  const isLocalTransit = mode === 'local' || mode === 'bus';

  // Fare value and label must come from the same primary mode; never label
  // airfare as a train/road fare when the specific option lacks a price.
  const primaryFare = isTrainPrimary
    ? flights.trainOption?.fareRange
    : isRoadPrimary
      ? flights.roadOption?.fareRange
      : isLocalTransit
        ? undefined
        : flights.fareRange;
  const primaryFareLabel = isTrainPrimary
    ? 'Est. train fare'
    : isRoadPrimary
      ? 'Est. road cost'
      : oneWay
        ? 'Est. one-way airfare'
        : 'Est. roundtrip airfare';

  // Ground-only route (road/drive, train, or local transit without flight duration)
  const isGroundOnly = (isRoadPrimary || isTrainPrimary || isLocalTransit) && !flights.duration;

  // Multi-modal transit applies ONLY when a genuine flight connects two distinct airports
  const hasDistinctAirports = Boolean(
    flights.departureAirport &&
    flights.arrivalAirport &&
    flights.departureAirport.trim().toLowerCase() !== flights.arrivalAirport.trim().toLowerCase()
  );

  const isMultiModal = isFlightPrimary &&
    hasDistinctAirports &&
    !isGroundOnly &&
    Boolean(flights.originToAirportTransit || flights.airportToDestinationTransit);

  const hasAlternatives = Boolean(flights.trainOption || flights.roadOption);
  const showFlightOption = Boolean(
    flights.duration || flights.fareRange || (flights.airlines && flights.airlines.length > 0)
  );
  const alternativesCount = [showFlightOption, Boolean(flights.trainOption), Boolean(flights.roadOption)].filter(
    Boolean
  ).length;
  const alternativesGridClass =
    alternativesCount >= 3
      ? 'md:grid-cols-3'
      : alternativesCount === 2
        ? 'md:grid-cols-2'
        : 'md:grid-cols-1';

  return (
    <div className="space-y-6">
      {/* Boarding-pass styled card */}
      <div className="relative overflow-hidden rounded-2xl border border-line bg-cream p-6 shadow-paper sm:p-8">
        <div className="pointer-events-none absolute -right-10 -top-10 h-56 w-56 rounded-full bg-marigold/10 blur-3xl" />

        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-line pb-6">
          <div className="flex min-w-0 items-center gap-3">
            <div className="shrink-0 rounded-full border border-terracotta/20 bg-terracotta/10 p-3 text-terracotta">
              {isTrainPrimary ? (
                <Train className="h-6 w-6" />
              ) : isRoadPrimary ? (
                <Car className="h-6 w-6" />
              ) : isLocalTransit ? (
                <Bus className="h-6 w-6" />
              ) : (
                <Plane className="h-6 w-6" />
              )}
            </div>
            <div className="min-w-0">
              <span className="text-[11px] font-bold uppercase tracking-[0.18em] text-terracotta">
                Getting there
              </span>
              <h3 className="break-words font-display text-xl font-semibold tracking-tight text-ink">
                Recommended transit path & options
              </h3>
            </div>
          </div>

          {primaryFare && (
            <div className="w-full rounded-2xl border border-forest/20 bg-forest/10 px-4 py-2.5 sm:w-auto sm:text-right">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-forest">
                {primaryFareLabel}
              </div>
              <div className="break-anywhere text-lg font-semibold text-forest">
                {primaryFare}
              </div>
            </div>
          )}
        </div>

        {/* Recommended mode callout */}
        {(flights.primaryMode || flights.modeRecommendation) && (
          <div className="mt-6 flex flex-col items-start justify-between gap-4 rounded-xl border border-terracotta/20 bg-terracotta/[0.04] p-5 sm:flex-row sm:items-center">
            <div className="flex min-w-0 items-start gap-3">
              <div className="mt-0.5 shrink-0 rounded-full bg-terracotta/10 p-2.5 text-terracotta">
                <Compass className="h-5 w-5" />
              </div>
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
                    Recommended option
                  </span>
                  {flights.primaryMode && (
                    <span className="shrink-0 rounded-full border border-forest/25 bg-forest/15 px-2.5 py-0.5 text-xs font-bold text-forest">
                      {formatTransitMode(flights)}
                    </span>
                  )}
                </div>
                {flights.modeRecommendation && (
                  <p className="break-anywhere max-w-2xl text-xs leading-relaxed text-ink/90 sm:text-sm">
                    <InlineMarkdown content={flights.modeRecommendation} />
                  </p>
                )}
                {flights.returnCity && (
                  <p className="text-xs text-muted">
                    Return from <span className="font-semibold text-ink">{flights.returnCity}</span>
                  </p>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Multi-medium comparison */}
        {hasAlternatives && (
          <div className="mt-6 space-y-3">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-muted">
              <Route className="h-4 w-4 text-terracotta" />
              <span>Transit options</span>
            </div>

            <div className={`grid grid-cols-1 gap-3 ${alternativesGridClass}`}>
              {/* Flight */}
              {(flights.duration || flights.fareRange || (flights.airlines && flights.airlines.length > 0)) && (
                <div className={`rounded-xl border p-4 transition-all ${
                  isFlightPrimary
                    ? 'border-terracotta/40 bg-terracotta/10 shadow-paper'
                    : 'border-line bg-paper'
                }`}>
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
                    <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-inkblue">
                      <Plane className="h-4 w-4" />
                      <span>Flight</span>
                    </div>
                    {isFlightPrimary && (
                      <span className="shrink-0 rounded-full border border-forest/25 bg-forest/15 px-2 py-0.5 text-[10px] font-bold text-forest">
                        Recommended
                      </span>
                    )}
                  </div>
                  <div className="break-anywhere text-sm font-semibold tracking-tight text-ink">
                    {flights.duration || 'Direct / connecting'}
                  </div>
                  {flights.fareRange && (
                    <div className="mt-1 break-anywhere text-xs font-semibold text-forest">
                      {flights.fareRange}
                    </div>
                  )}
                  <p className="mt-2 break-anywhere text-xs leading-relaxed text-muted">
                    {flights.airlines && flights.airlines.length > 0 ? `Carriers: ${flights.airlines.slice(0, 3).join(', ')}` : 'Air travel route'}
                  </p>
                </div>
              )}

              {/* Train */}
              {flights.trainOption && (
                <div className={`rounded-xl border p-4 transition-all ${
                  isTrainPrimary
                    ? 'border-terracotta/40 bg-terracotta/10 shadow-paper'
                    : 'border-line bg-paper'
                }`}>
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
                    <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#8A5A00]">
                      <Train className="h-4 w-4" />
                      <span>Train / rail</span>
                    </div>
                    {isTrainPrimary && (
                      <span className="shrink-0 rounded-full border border-forest/25 bg-forest/15 px-2 py-0.5 text-[10px] font-bold text-forest">
                        Recommended
                      </span>
                    )}
                  </div>
                  <div className="break-anywhere text-sm font-semibold tracking-tight text-ink">
                    {flights.trainOption.duration || 'Express rail'}
                  </div>
                  {flights.trainOption.fareRange && (
                    <div className="mt-1 break-anywhere text-xs font-semibold text-forest">
                      {flights.trainOption.fareRange}
                    </div>
                  )}
                  <p className="mt-2 break-anywhere text-xs leading-relaxed text-muted">
                    {flights.trainOption.operators && flights.trainOption.operators.length > 0
                      ? flights.trainOption.operators.join(', ')
                      : (flights.trainOption.details || 'Express rail connection')}
                  </p>
                  {flights.trainOption.terminals && flights.trainOption.terminals.length > 0 && (
                    <div className="mt-1 break-anywhere font-mono text-[11px] text-muted">
                      {flights.trainOption.terminals.join(' to ')}
                    </div>
                  )}
                </div>
              )}

              {/* Road */}
              {flights.roadOption && (
                <div className={`rounded-xl border p-4 transition-all ${
                  isRoadPrimary
                    ? 'border-terracotta/40 bg-terracotta/10 shadow-paper'
                    : 'border-line bg-paper'
                }`}>
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
                    <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-forest">
                      <Car className="h-4 w-4" />
                      <span>Road / drive / cab</span>
                    </div>
                    {isRoadPrimary && (
                      <span className="shrink-0 rounded-full border border-forest/25 bg-forest/15 px-2 py-0.5 text-[10px] font-bold text-forest">
                        Recommended
                      </span>
                    )}
                  </div>
                  <div className="break-anywhere text-sm font-semibold tracking-tight text-ink">
                    {flights.roadOption.duration || 'Highway route'}
                  </div>
                  {flights.roadOption.fareRange && (
                    <div className="mt-1 break-anywhere text-xs font-semibold text-forest">
                      {flights.roadOption.fareRange}
                    </div>
                  )}
                  <p className="mt-2 break-anywhere text-xs leading-relaxed text-muted">
                    {flights.roadOption.operators && flights.roadOption.operators.length > 0
                      ? flights.roadOption.operators.join(', ')
                      : (flights.roadOption.details || 'Expressway and road corridor')}
                  </p>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Multi-modal breakdown */}
        {isMultiModal && (
          <div className="mt-6 space-y-4 rounded-xl border border-line bg-paper p-5">
            <div className="flex items-center gap-2">
              <Route className="h-4 w-4 text-terracotta" />
              <span className="text-xs font-bold uppercase tracking-[0.18em] text-terracotta">
                Door-to-door transit breakdown
              </span>
            </div>

            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              <div className="min-w-0 space-y-2 rounded-xl border border-line bg-cream p-4">
                <div className="flex items-center gap-2 text-xs font-semibold text-muted">
                  <Car className="h-4 w-4 shrink-0 text-inkblue" />
                  <span>Leg 1: ground transfer</span>
                </div>
                <div className="break-anywhere text-sm font-semibold text-ink">
                  {originDisplay || 'Origin'} <span className="text-muted">to</span> {flights.departureAirport || 'Departure airport'}
                </div>
                <p className="break-anywhere text-xs leading-relaxed text-ink/90">
                  {flights.originToAirportTransit || 'Direct access to departure airport'}
                </p>
              </div>

              <div className="min-w-0 space-y-2 rounded-xl border border-line bg-cream p-4">
                <div className="flex items-center gap-2 text-xs font-semibold text-muted">
                  <Plane className="h-4 w-4 shrink-0 text-terracotta" />
                  <span>Leg 2: flight route</span>
                </div>
                <div className="break-anywhere text-sm font-semibold text-ink">
                  {flights.departureAirport || 'Departure airport'} <span className="text-muted">to</span> {flights.arrivalAirport || 'Arrival airport'}
                </div>
                <p className="break-anywhere text-xs leading-relaxed text-ink/90">
                  {flights.duration ? `${flights.duration} flight` : 'Scheduled flight'}
                  {flights.airlines && flights.airlines.length > 0 ? ` via ${flights.airlines.slice(0, 2).join(', ')}` : ''}
                </p>
              </div>

              <div className="min-w-0 space-y-2 rounded-xl border border-line bg-cream p-4">
                <div className="flex items-center gap-2 text-xs font-semibold text-muted">
                  <Train className="h-4 w-4 shrink-0 text-forest" />
                  <span>Leg 3: ground transfer</span>
                </div>
                <div className="break-anywhere text-sm font-semibold text-ink">
                  {flights.arrivalAirport || 'Arrival airport'} <span className="text-muted">to</span> {destinationDisplay}
                </div>
                <p className="break-anywhere text-xs leading-relaxed text-ink/90">
                  {flights.airportToDestinationTransit || 'Direct access to destination'}
                </p>
              </div>
            </div>
          </div>
        )}

        {/* Route visual */}
        <div className="my-4 flex flex-col items-center justify-between gap-6 rounded-xl border border-line bg-paper p-6 py-6 md:flex-row">
          <div className="min-w-0 max-w-full text-center md:text-left">
            <div className="text-xs font-semibold uppercase tracking-widest text-muted">
              Origin
            </div>
            <div className="mt-0.5 break-anywhere font-display text-2xl font-semibold tracking-tight text-ink">
              {originDisplay || 'Departure hub'}
            </div>
            <div className="mt-1 break-anywhere text-xs text-muted">
              {isMultiModal && flights.departureAirport
                ? `Via ${flights.departureAirport}`
                : isTrainPrimary && flights.trainOption?.terminals?.[0]
                  ? `Station: ${flights.trainOption.terminals[0]}`
                  : isRoadPrimary && flights.roadOption?.operators?.[0]
                    ? `Corridor: ${flights.roadOption.operators[0]}`
                    : isLocalTransit
                      ? 'Local transit'
                      : flights.departureAirport && !isGroundOnly
                        ? `Airport: ${flights.departureAirport}`
                        : (flights.origin ? 'Departure gateway' : 'Origin location')}
            </div>
          </div>

          <div className="flex w-full min-w-[130px] flex-1 flex-col items-center px-4 md:w-auto">
            {(flights.duration || flights.trainOption?.duration || flights.roadOption?.duration) && (
              <div className="mb-2 flex items-center justify-center gap-2 text-xs font-medium text-muted">
                <Clock className="h-3.5 w-3.5 text-terracotta" />
                <span>
                  {isTrainPrimary
                    ? (flights.trainOption?.duration || flights.duration)
                    : isRoadPrimary
                      ? (flights.roadOption?.duration || flights.duration)
                      : (flights.duration || flights.trainOption?.duration || flights.roadOption?.duration)}
                </span>
              </div>
            )}

            <div className="flex w-full items-center gap-3">
              <div className="h-2 w-2 shrink-0 rounded-full bg-terracotta" />
              <div className="relative flex flex-1 items-center">
                <div className="w-full border-t-2 border-dashed border-line" />
                {isTrainPrimary ? (
                  <Train className="absolute left-1/2 h-4 w-4 -translate-x-1/2 text-[#8A5A00]" />
                ) : isRoadPrimary ? (
                  <Car className="absolute left-1/2 h-4 w-4 -translate-x-1/2 text-forest" />
                ) : isLocalTransit ? (
                  <Bus className="absolute left-1/2 h-4 w-4 -translate-x-1/2 text-forest" />
                ) : (
                  <Plane className="absolute left-1/2 h-4 w-4 -translate-x-1/2 rotate-90 text-terracotta" />
                )}
              </div>
              <div className="h-2 w-2 shrink-0 rounded-full bg-forest" />
            </div>
          </div>

          <div className="min-w-0 max-w-full text-center md:text-right">
            <div className="text-xs font-semibold uppercase tracking-widest text-muted">
              Destination
            </div>
            <div className="mt-0.5 break-anywhere font-display text-2xl font-semibold tracking-tight text-ink">
              {destinationDisplay}
            </div>
            <div className="mt-1 break-anywhere text-xs text-muted">
              {isMultiModal && flights.arrivalAirport
                ? `Via ${flights.arrivalAirport}`
                : isTrainPrimary && flights.trainOption?.terminals?.[1]
                  ? `Station: ${flights.trainOption.terminals[1]}`
                  : isRoadPrimary
                    ? 'Direct road arrival'
                    : isLocalTransit
                      ? 'Local arrival'
                      : flights.arrivalAirport && !isGroundOnly
                        ? `Airport: ${flights.arrivalAirport}`
                        : 'Arrival gateway'}
            </div>
          </div>
        </div>

        {/* Booking shortcuts */}
        {bookingLinks.length > 0 && (
          <div className="mt-4 flex flex-col gap-3 rounded-xl border border-forest/20 bg-forest/[0.06] p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex min-w-0 items-start gap-2.5">
              <div className="mt-0.5 shrink-0 rounded-full bg-forest/10 p-2 text-forest">
                <Ticket className="h-4 w-4" />
              </div>
              <div className="min-w-0">
                <div className="text-[11px] font-bold uppercase tracking-[0.18em] text-forest">
                  Compare live fares
                </div>
                <p className="mt-0.5 break-anywhere text-xs leading-relaxed text-muted">
                  Live fares for {originDisplay || 'your origin'} to {destinationDisplay}
                  {travelDates ? ` · ${travelDates}` : ''}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              {bookingLinks.map((link, index) => (
                <a
                  key={link.id}
                  href={link.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  title={link.label}
                  aria-label={`${link.label} (opens in a new tab)`}
                  className={`inline-flex max-w-full items-center gap-1.5 rounded-full px-3.5 py-2 text-xs font-semibold transition ${
                    index === 0
                      ? 'border border-terracotta bg-terracotta text-cream hover:bg-[#8F371A]'
                      : 'border border-forest/25 bg-paper text-forest hover:border-forest/40 hover:bg-forest/5'
                  }`}
                >
                  <span className="break-anywhere">{link.provider}</span>
                  <ArrowUpRight aria-hidden="true" className="h-3 w-3 shrink-0 opacity-80" />
                </a>
              ))}
            </div>
          </div>
        )}

        {/* Airport & carrier chips */}
        <div className="grid grid-cols-1 gap-4 pt-2 md:grid-cols-2">
          {flights.airlines && flights.airlines.length > 0 && !isGroundOnly && (
            <div className="rounded-xl border border-line bg-paper p-4">
              <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">
                Recommended carriers
              </div>
              <div className="flex flex-wrap gap-2">
                {flights.airlines.map((airline, idx) => (
                  <span
                    key={idx}
                    className="max-w-full break-anywhere rounded-lg border border-line bg-cream px-3 py-1 text-xs font-medium leading-snug text-ink"
                  >
                    {airline}
                  </span>
                ))}
              </div>
            </div>
          )}

          {flights.airports && flights.airports.length > 0 && !isGroundOnly && (
            <div className="rounded-xl border border-line bg-paper p-4">
              <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">
                Key airports & gateways
              </div>
              <div className="flex flex-wrap gap-2">
                {flights.airports.map((airport, idx) => (
                  <span
                    key={idx}
                    className="max-w-full break-anywhere rounded-lg border border-line bg-cream px-3 py-1 text-xs font-medium leading-snug text-ink"
                  >
                    {airport}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Booking advisory */}
        {flights.seasonTips && (
          <div className="mt-4 flex items-start gap-3 rounded-xl border border-marigold/30 bg-marigold/10 p-4">
            <AlertCircle className="mt-0.5 h-5 w-5 flex-shrink-0 text-[#8A5A00]" />
            <div className="break-anywhere text-xs leading-relaxed text-ink/90">
              <strong className="font-semibold text-[#8A5A00]">Booking advisory: </strong>
              <InlineMarkdown content={flights.seasonTips} />
            </div>
          </div>
        )}

        {/* Raw toggle */}
        {!printMode && flights.rawText?.trim() && (
          <div className="mt-6 flex items-center justify-end border-t border-line pt-5">
            <button
              type="button"
              onClick={() => setShowRaw(!showRaw)}
              className="flex items-center gap-1.5 rounded-full border border-line bg-cream px-3 py-1.5 text-xs text-muted transition hover:border-terracotta/30 hover:text-ink"
            >
              <span>{showRaw ? 'Hide raw transit notes' : 'View full transit notes'}</span>
              {showRaw ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
            </button>
          </div>
        )}
      </div>

      {printMode && flights.rawText?.trim() && (
        <div className="mt-4 rounded-2xl border border-line bg-paper p-6">
          <MarkdownRenderer content={flights.rawText} />
        </div>
      )}

      {!printMode && showRaw && flights.rawText?.trim() && (
        <div className="rounded-2xl border border-line bg-paper p-6">
          <MarkdownRenderer content={flights.rawText} />
        </div>
      )}
    </div>
  );
};

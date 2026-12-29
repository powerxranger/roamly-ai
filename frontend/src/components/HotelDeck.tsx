import React from 'react';
import { Hotel, MapPin, Compass, Star, CheckCircle, ArrowUpRight } from 'lucide-react';
import { ParsedHotelItem } from '../types';
import { buildHotelBookingLinks } from '../utils/bookingLinks';
import { groupHotelsByCity, isMultiCityStay } from '../utils/hotelStays';
import { InlineMarkdown } from './MarkdownRenderer';

const cleanHotelDescription = (description: string): string =>
  description
    .replace(/^#{1,6}\s*/gm, '')
    .replace(/^\s*(?:\d+\.|[-*+])\s+/gm, '')
    .trim();

interface HotelDeckProps {
  hotels: ParsedHotelItem[];
  destination: string;
  travelDates?: string;
  travelStartDate?: string;
  travelEndDate?: string;
  nights?: number;
  travelerCount?: number;
  stayChoice?: string;
}

export const HotelDeck: React.FC<HotelDeckProps> = ({
  hotels,
  destination,
  travelDates,
  travelStartDate,
  travelEndDate,
  nights,
  travelerCount,
  stayChoice,
}) => {
  const choice = (stayChoice || '').trim().toLowerCase();
  const isChosen = (hotel: ParsedHotelItem) =>
    Boolean(choice && hotel.name.trim().toLowerCase() === choice);
  const allStayLinks = React.useMemo(
    () =>
      buildHotelBookingLinks({
        destination,
        travelDates,
        travelStartDate,
        travelEndDate,
        nights,
        adults: travelerCount && travelerCount > 0 ? travelerCount : undefined,
      }),
    [destination, travelDates, travelStartDate, travelEndDate, nights, travelerCount]
  );
  const multiCity = React.useMemo(() => isMultiCityStay(hotels), [hotels]);
  const stayGroups = React.useMemo(() => groupHotelsByCity(hotels), [hotels]);

  const getTierBadge = (tier: ParsedHotelItem['tier'], recommendedLabel = 'Recommended') => {
    switch (tier) {
      case 'Luxury':
        return (
          <span className="inline-flex items-center gap-1 rounded-full border border-marigold/30 bg-marigold/10 px-3 py-1 text-xs font-semibold text-[#8A5A00]">
            <Star className="h-3 w-3 fill-marigold text-marigold" />
            <span>Luxury</span>
          </span>
        );
      case 'Boutique':
        return (
          <span className="inline-flex items-center gap-1 rounded-full border border-inkblue/25 bg-inkblue/10 px-3 py-1 text-xs font-semibold text-inkblue">
            <Compass className="h-3 w-3 text-inkblue" />
            <span>Boutique</span>
          </span>
        );
      case 'Value':
        return (
          <span className="inline-flex items-center gap-1 rounded-full border border-forest/25 bg-forest/10 px-3 py-1 text-xs font-semibold text-forest">
            <CheckCircle className="h-3 w-3 text-forest" />
            <span>Smart value</span>
          </span>
        );
      default:
        return (
          <span className="inline-flex items-center gap-1 rounded-full border border-terracotta/20 bg-terracotta/10 px-3 py-1 text-xs font-semibold text-terracotta">
            <Hotel className="h-3 w-3 text-terracotta" />
            <span>{recommendedLabel}</span>
          </span>
        );
    }
  };

  const renderHotelCard = (
    hotel: ParsedHotelItem,
    index: number,
    { wide = false, neutralBadge = false, chosen = false }: { wide?: boolean; neutralBadge?: boolean; chosen?: boolean } = {}
  ) => (
    <div
      key={`${hotel.city || ''}-${hotel.name}-${index}`}
      className={`group relative rounded-2xl border border-line bg-cream p-6 shadow-paper transition-all duration-300 hover:-translate-y-0.5 hover:border-terracotta/40 ${
        wide
          ? 'flex flex-col gap-5 sm:p-7 md:flex-row md:items-stretch md:justify-between md:gap-8'
          : 'flex flex-col justify-between'
      }`}
    >
      <div className={wide ? 'min-w-0 flex-1' : ''}>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          {chosen ? (
            <span className="inline-flex items-center gap-1 rounded-full border border-forest/25 bg-forest/10 px-3 py-1 text-xs font-semibold text-forest">
              <CheckCircle className="h-3 w-3 text-forest" />
              <span>Budgeted pick</span>
            </span>
          ) : neutralBadge ? (
            getTierBadge('Recommended', 'Our pick')
          ) : (
            getTierBadge(hotel.tier)
          )}
          {hotel.priceRange && (
            <span className="break-anywhere rounded-lg border border-forest/20 bg-forest/10 px-2.5 py-1 text-xs font-semibold text-forest">
              {hotel.priceRange}
            </span>
          )}
        </div>

        <h4 className="break-words font-display text-lg font-semibold tracking-tight text-ink transition-colors group-hover:text-terracotta">
          {hotel.name}
        </h4>

        {hotel.location && (
          <div className="mb-3 mt-1 flex items-start gap-1.5 text-xs text-muted">
            <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-terracotta" />
            <span className="line-clamp-2 break-anywhere" title={hotel.location}>{hotel.location}</span>
          </div>
        )}

        <p className="mt-2 line-clamp-4 break-anywhere text-xs leading-relaxed text-ink/90 print:line-clamp-none">
          <InlineMarkdown content={cleanHotelDescription(hotel.description)} />
        </p>
      </div>

      <div
        className={
          wide
            ? 'flex flex-col justify-between gap-4 border-t border-line pt-5 md:w-72 md:shrink-0 md:border-l md:border-t-0 md:pl-8 md:pt-0'
            : 'mt-4 space-y-3 border-t border-line pt-4'
        }
      >
        {hotel.amenities && hotel.amenities.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {hotel.amenities.map((amenity, i) => (
              <span
                key={i}
                className="max-w-full break-anywhere rounded-lg border border-line bg-paper px-2.5 py-1 text-[11px] leading-snug text-muted"
              >
                {amenity}
              </span>
            ))}
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          {buildHotelBookingLinks({
            destination: hotel.city || destination,
            hotelName: hotel.name,
            // The trip-wide date range only fits single-city stays; multi-city
            // cards search their own city without wrong dates.
            travelDates: multiCity ? undefined : travelDates,
            travelStartDate: multiCity ? undefined : travelStartDate,
            travelEndDate: multiCity ? undefined : travelEndDate,
            nights: hotel.nights ?? (multiCity ? undefined : nights),
            adults: travelerCount && travelerCount > 0 ? travelerCount : undefined,
          }).map((link, linkIndex) => (
            <a
              key={link.id}
              href={link.url}
              target="_blank"
              rel="noopener noreferrer"
              title={link.label}
              aria-label={`${link.label} (opens in a new tab)`}
              className={`inline-flex max-w-full items-center gap-1.5 rounded-full px-3 py-1.5 text-[11px] font-semibold transition ${
                linkIndex === 0
                  ? 'border border-terracotta bg-terracotta text-cream hover:bg-[#8F371A]'
                  : 'border border-line bg-paper text-ink hover:border-terracotta/40 hover:text-terracotta'
              }`}
            >
              <span className="break-anywhere">{link.label}</span>
              <ArrowUpRight aria-hidden="true" className="h-3 w-3 shrink-0 opacity-80" />
            </a>
          ))}
        </div>
      </div>
    </div>
  );

  const gridClassFor = (count: number) =>
    count === 2
      ? 'grid grid-cols-1 gap-5 md:grid-cols-2'
      : 'grid grid-cols-1 gap-5 md:grid-cols-2 lg:grid-cols-3';

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <span className="text-[11px] font-bold uppercase tracking-[0.18em] text-terracotta">
            Places to stay
          </span>
          <h3 className="font-display text-2xl font-semibold tracking-tight text-ink">
            {multiCity ? "Where you'll stay" : 'Hotel options'}
          </h3>
        </div>

        {!multiCity && (
          <div className="flex flex-wrap items-center gap-2">
            {allStayLinks.map((link) => (
              <a
                key={link.id}
                href={link.url}
                target="_blank"
                rel="noopener noreferrer"
                title={link.label}
                aria-label={`${link.label} (opens in a new tab)`}
                className="flex max-w-full items-center gap-1.5 rounded-full border border-forest/25 bg-forest/10 px-3 py-1.5 text-xs font-semibold text-forest transition hover:border-forest/40 hover:bg-forest/15"
              >
                <span className="break-anywhere">{link.provider}</span>
                <ArrowUpRight aria-hidden="true" className="h-3.5 w-3.5 shrink-0 opacity-80" />
              </a>
            ))}
          </div>
        )}
      </div>

      {multiCity ? (
        <div className="space-y-7">
          {stayGroups.map((group, groupIndex) => (
            <section key={`${group.city}-${groupIndex}`} className="space-y-3">
              <div className="flex flex-wrap items-center gap-2.5">
                <h4 className="font-display text-xl font-semibold tracking-tight text-ink">
                  {group.city}
                </h4>
                {group.nights !== undefined && (
                  <span className="rounded-full border border-line bg-cream px-2.5 py-1 text-xs font-semibold text-muted">
                    {group.nights} {group.nights === 1 ? 'night' : 'nights'}
                  </span>
                )}
              </div>
              {group.hotels.length === 1 ? (
                renderHotelCard(group.hotels[0], 0, { wide: true, neutralBadge: true })
              ) : (
                <div className={gridClassFor(group.hotels.length)}>
                  {group.hotels.map((hotel, index) => renderHotelCard(hotel, index))}
                </div>
              )}
            </section>
          ))}
        </div>
      ) : hotels.length === 1 ? (
        renderHotelCard(hotels[0], 0, { wide: true, chosen: isChosen(hotels[0]) })
      ) : (
        <div className={gridClassFor(hotels.length)}>
          {hotels.map((hotel, index) =>
            renderHotelCard(hotel, index, { chosen: isChosen(hotel) })
          )}
        </div>
      )}
    </div>
  );
};

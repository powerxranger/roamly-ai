import React, { useState } from 'react';
import { Hotel, MapPin, Compass, Star, CheckCircle, ChevronDown, ChevronUp, ArrowUpRight } from 'lucide-react';
import { ParsedHotelItem } from '../types';
import { buildHotelBookingLinks } from '../utils/bookingLinks';
import { InlineMarkdown, MarkdownRenderer } from './MarkdownRenderer';

const cleanHotelDescription = (description: string): string =>
  description
    .replace(/^#{1,6}\s*/gm, '')
    .replace(/^\s*(?:\d+\.|[-*+])\s+/gm, '')
    .trim();

interface HotelDeckProps {
  hotels: ParsedHotelItem[];
  destination: string;
  travelDates?: string;
  nights?: number;
  rawText?: string;
  printMode?: boolean;
}

export const HotelDeck: React.FC<HotelDeckProps> = ({
  hotels,
  destination,
  travelDates,
  nights,
  rawText,
  printMode = false,
}) => {
  const [showRaw, setShowRaw] = useState(false);

  const allStayLinks = React.useMemo(
    () => buildHotelBookingLinks({ destination, travelDates, nights }),
    [destination, travelDates, nights]
  );

  const getTierBadge = (tier: ParsedHotelItem['tier']) => {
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
            <span>Recommended</span>
          </span>
        );
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <span className="text-[11px] font-bold uppercase tracking-[0.18em] text-terracotta">
            Places to stay
          </span>
          <h3 className="font-display text-2xl font-semibold tracking-tight text-ink">
            Hotel options
          </h3>
        </div>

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

          {!printMode && (
            <button
              type="button"
              onClick={() => setShowRaw(!showRaw)}
              className="flex items-center gap-1 rounded-full border border-line bg-cream px-3 py-1.5 text-xs text-muted transition hover:border-terracotta/30 hover:text-ink"
            >
              <span>{showRaw ? 'Hide details' : 'View full details'}</span>
              {showRaw ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
            </button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-5 md:grid-cols-2 lg:grid-cols-3">
        {hotels.map((hotel, index) => (
          <div
            key={index}
            className="group relative flex flex-col justify-between rounded-2xl border border-line bg-cream p-6 shadow-paper transition-all duration-300 hover:-translate-y-0.5 hover:border-terracotta/40"
          >
            <div>
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                {getTierBadge(hotel.tier)}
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

            <div className="mt-4 space-y-3 border-t border-line pt-4">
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
                  destination,
                  hotelName: hotel.name,
                  travelDates,
                  nights,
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
        ))}
      </div>

      {!printMode && showRaw && rawText && (
        <div className="rounded-2xl border border-line bg-paper p-6">
          <MarkdownRenderer content={rawText} />
        </div>
      )}
    </div>
  );
};

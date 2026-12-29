import { ParsedHotelItem } from '../types';

export interface HotelStayGroup {
  city: string;
  nights?: number;
  hotels: ParsedHotelItem[];
}

const hotelCity = (hotel: ParsedHotelItem): string | undefined => {
  const city = (hotel.city || '').trim();
  return city || undefined;
};

const positiveNights = (hotel: ParsedHotelItem): number | undefined =>
  typeof hotel.nights === 'number' && hotel.nights > 0 ? hotel.nights : undefined;

/** True when the stays cover more than one named city/base. */
export function isMultiCityStay(hotels: ParsedHotelItem[]): boolean {
  const cities = new Set(
    hotels
      .map(hotelCity)
      .filter((city): city is string => Boolean(city))
      .map((city) => city.toLowerCase())
  );
  return cities.size > 1;
}

/**
 * Group hotel options by base city in visiting order.
 *
 * Single-city and legacy plans (no `city` on their hotels) come back as one
 * unlabelled group, preserving the flat tier-comparison deck. Multi-city plans
 * group per base so each city has its own stays and night count.
 */
export function groupHotelsByCity(hotels: ParsedHotelItem[]): HotelStayGroup[] {
  if (hotels.length === 0) return [];

  if (!isMultiCityStay(hotels)) {
    const city = hotels.map(hotelCity).find((value): value is string => Boolean(value)) || '';
    const nights = hotels.map(positiveNights).find((value): value is number => Boolean(value));
    return [{ city, nights, hotels }];
  }

  const groups: HotelStayGroup[] = [];
  let lastKey: string | null = null;
  let group: HotelStayGroup | null = null;

  for (const hotel of hotels) {
    const rawCity = hotelCity(hotel) || 'Other stays';
    const key = rawCity.toLowerCase();
    if (!group || key !== lastKey) {
      group = { city: rawCity, hotels: [] };
      groups.push(group);
      lastKey = key;
    }
    group.hotels.push(hotel);
    if (group.nights === undefined) {
      group.nights = positiveNights(hotel);
    }
  }

  return groups;
}

/** Ordered base-city names for multi-city plans (empty for single-city). */
export function stayCityNames(hotels: ParsedHotelItem[]): string[] {
  if (!isMultiCityStay(hotels)) return [];
  return groupHotelsByCity(hotels)
    .map((group) => group.city)
    .filter((city) => city && city !== 'Other stays');
}

import { describe, expect, it } from 'vitest';
import { ParsedHotelItem } from '../types';
import { groupHotelsByCity, isMultiCityStay, stayCityNames } from './hotelStays';

const hotel = (overrides: Partial<ParsedHotelItem>): ParsedHotelItem => ({
  name: 'Example Hotel',
  tier: 'Recommended',
  description: 'A stay.',
  ...overrides,
});

describe('hotelStays', () => {
  it('keeps single-city tier options as one flat group', () => {
    const hotels = [
      hotel({ name: 'Lux', tier: 'Luxury' }),
      hotel({ name: 'Boutique stay', tier: 'Boutique' }),
      hotel({ name: 'Value stay', tier: 'Value' }),
    ];

    expect(isMultiCityStay(hotels)).toBe(false);
    expect(groupHotelsByCity(hotels)).toEqual([{ city: '', hotels }]);
    expect(stayCityNames(hotels)).toEqual([]);
  });

  it('keeps legacy plans without city fields as one flat group', () => {
    const hotels = [
      hotel({ name: 'The Liberty Hotel', tier: 'Luxury', location: 'Boston' }),
      hotel({ name: 'Hotel Beacon', tier: 'Boutique', location: 'New York City' }),
      hotel({ name: 'Hampton Inn', tier: 'Value', location: 'Washington, D.C.' }),
    ];

    expect(isMultiCityStay(hotels)).toBe(false);
    expect(groupHotelsByCity(hotels)).toHaveLength(1);
  });

  it('groups multi-city stays by base city in visiting order', () => {
    const hotels = [
      hotel({ name: 'The Liberty Hotel', tier: 'Luxury', city: 'Boston', nights: 4 }),
      hotel({ name: 'Hotel Beacon', tier: 'Boutique', city: 'New York City', nights: 5 }),
      hotel({
        name: 'Hampton Inn Washington, D.C./White House',
        tier: 'Value',
        city: 'Washington, D.C.',
        nights: 5,
      }),
    ];

    const groups = groupHotelsByCity(hotels);

    expect(isMultiCityStay(hotels)).toBe(true);
    expect(stayCityNames(hotels)).toEqual(['Boston', 'New York City', 'Washington, D.C.']);
    expect(groups.map((group) => [group.city, group.nights, group.hotels.length])).toEqual([
      ['Boston', 4, 1],
      ['New York City', 5, 1],
      ['Washington, D.C.', 5, 1],
    ]);
  });

  it('merges same-city alternatives and preserves their nights', () => {
    const hotels = [
      hotel({ name: 'Hotel A', city: 'Boston', nights: 4 }),
      hotel({ name: 'Hotel B', city: ' boston ', nights: 4 }),
      hotel({ name: 'Hotel C', city: 'New York City', nights: 5 }),
    ];

    const groups = groupHotelsByCity(hotels);

    expect(groups.map((group) => group.city)).toEqual(['Boston', 'New York City']);
    expect(groups[0].hotels.map((item) => item.name)).toEqual(['Hotel A', 'Hotel B']);
    expect(groups[0].nights).toBe(4);
  });

  it('keeps a repeated hub as separate stays in visiting order', () => {
    const hotels = [
      hotel({ name: 'Leh first stay', city: 'Leh', nights: 3 }),
      hotel({ name: 'Nubra camp', city: 'Nubra Valley', nights: 2 }),
      hotel({ name: 'Pangong camp', city: 'Pangong Lake', nights: 1 }),
      hotel({ name: 'Leh final stay', city: 'Leh', nights: 1 }),
    ];

    const groups = groupHotelsByCity(hotels);

    expect(groups.map((item) => [item.city, item.nights, item.hotels.length])).toEqual([
      ['Leh', 3, 1],
      ['Nubra Valley', 2, 1],
      ['Pangong Lake', 1, 1],
      ['Leh', 1, 1],
    ]);
  });

  it('keeps city-less hotels in an Other stays group for multi-city plans', () => {
    const hotels = [
      hotel({ name: 'City stay', city: 'Boston', nights: 4 }),
      hotel({ name: 'City stay 2', city: 'New York City', nights: 5 }),
      hotel({ name: 'Mystery stay' }),
    ];

    const groups = groupHotelsByCity(hotels);

    expect(groups.map((group) => group.city)).toEqual(['Boston', 'New York City', 'Other stays']);
    expect(stayCityNames(hotels)).toEqual(['Boston', 'New York City']);
  });
});

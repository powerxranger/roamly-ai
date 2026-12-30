// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { FlightBoard } from './FlightBoard';
import { HotelDeck } from './HotelDeck';
import { TripHeader } from './TripHeader';
import { ParsedFlightInfo, ParsedHotelItem, ParsedTripPlan } from '../types';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const hotel: ParsedHotelItem = {
  name: 'Hawa Mahal Heritage',
  tier: 'Boutique',
  priceRange: '₹4,000 - ₹5,000',
  location: 'Old City',
  description: 'Heritage stay near the bazaar.',
};

const flight: ParsedFlightInfo = {
  origin: 'Delhi',
  destination: 'Jaipur',
  primaryMode: 'Flight',
  fareRange: '₹8,000',
  rawText: '',
};

describe('audit regression components', () => {
  it('uses structured check-in/out dates in hotel booking links', () => {
    const { container } = render(
      <HotelDeck
        hotels={[hotel]}
        destination="Jaipur"
        travelDates="Dec 20 to 25, 2026"
        travelStartDate="2026-12-20"
        travelEndDate="2026-12-25"
      />
    );
    const booking = [...container.querySelectorAll('a')].find((a) =>
      a.href.includes('booking.com')
    );
    expect(booking?.href).toContain('checkin=2026-12-20');
    expect(booking?.href).toContain('checkout=2026-12-25');
  });

  it('shows the road fare when a road trip also has a return flight', () => {
    render(
      <FlightBoard
        flights={{
          ...flight,
          primaryMode: 'Road / Drive',
          duration: undefined,
          roadOption: {
            mode: 'Road / Drive',
            duration: '5h',
            fareRange: '₹3,000',
          },
        }}
        destination="Jaipur"
      />
    );
    const label = screen.getByText('Est. road cost');
    expect(label.parentElement?.textContent).toContain('₹3,000');
    expect(label.parentElement?.textContent).not.toContain('₹8,000');
  });

  it('shows the actual transit arrival city instead of a broad trip title', () => {
    render(
      <FlightBoard
        flights={{ ...flight, destination: 'Bangkok' }}
        destination="Thailand"
      />
    );
    expect(screen.getAllByText(/Bangkok/).length).toBeGreaterThan(0);
    expect(screen.queryByText('Thailand')).toBeNull();
  });

  it('renders local transit without flight-only wording', () => {
    render(
      <FlightBoard
        flights={{
          ...flight,
          primaryMode: 'Local Transit',
          modeSummary: 'Local metro and bus',
          duration: undefined,
          fareRange: undefined,
        }}
        destination="Tokyo"
      />
    );
    expect(screen.queryByText('Est. roundtrip airfare')).toBeNull();
    expect(screen.queryByText('Departure gateway')).toBeNull();
    expect(screen.getAllByText(/local transit/i).length).toBeGreaterThan(0);
  });

  it('does not label airfare as train fare when train pricing is missing', () => {
    render(
      <FlightBoard
        flights={{
          ...flight,
          primaryMode: 'Train',
          duration: undefined,
          fareRange: '₹8,000',
        }}
        destination="Jaipur"
      />
    );
    expect(screen.queryByText('Est. train fare')).toBeNull();
  });

  it('normalizes legacy mode spellings such as Rail and Road', () => {
    render(
      <FlightBoard
        flights={{
          ...flight,
          primaryMode: 'Road',
          duration: undefined,
          roadOption: {
            mode: 'Road / Drive',
            duration: '5h drive',
            fareRange: '₹3,000',
          },
        }}
        destination="Jaipur"
      />
    );
    const label = screen.getByText('Est. road cost');
    expect(label.parentElement?.textContent).toContain('₹3,000');
    expect(label.parentElement?.textContent).not.toContain('₹8,000');
  });

  it('reserves hero height while the destination image lookup is loading', () => {
    const plan = {
      destinationTitle: 'Thailand',
      origin: 'Sydney',
      durationLabel: '10 Days',
      flights: flight,
      hotels: [],
    } as unknown as ParsedTripPlan;
    const { container, rerender } = render(<TripHeader plan={plan} heroImageLoading />);

    expect(container.querySelector('.animate-pulse')).toBeTruthy();
    rerender(<TripHeader plan={plan} heroImage={null} heroImageLoading={false} />);
    expect(container.querySelector('.animate-pulse')).toBeNull();
  });

  it('notifies the app which plan to print before printing', async () => {
    const plan = {
      destinationTitle: 'Jaipur',
      origin: 'Delhi',
      durationLabel: '3 Days',
      flights: flight,
      hotels: [hotel],
    } as unknown as ParsedTripPlan;
    const onPrint = vi.fn();
    const printSpy = vi.spyOn(window, 'print').mockImplementation(() => {});
    render(<TripHeader plan={plan} onPrint={onPrint} />);

    fireEvent.click(screen.getByRole('button', { name: /save as pdf/i }));
    await new Promise((resolve) => setTimeout(resolve, 10));

    expect(onPrint).toHaveBeenCalledTimes(1);
    expect(printSpy).toHaveBeenCalledTimes(1);
  });
});

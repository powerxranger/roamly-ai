// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { TripOverview } from './TripOverview';
import { ParsedTripPlan } from '../types';

afterEach(cleanup);

const plan = {
  destinationTitle: 'Thailand',
  durationLabel: '10 Days',
  estimatedBudget: 'Per person: AUD 1,857.50 = Flights AUD 975 + Stays AUD 262.50',
  currencyCode: 'AUD',
  budgetItems: [
    { category: 'transport', label: 'Flights', amount: 975 },
    { category: 'stays', label: 'Stays', amount: 262.5 },
  ],
  overviewSummary: 'Ten days across Thailand.',
  weather: { packingList: [], temperature: '24?C - 34?C' },
  flights: {
    rawText: '',
    primaryMode: 'Flight',
    modeSummary: 'Fly Sydney to Bangkok',
    routeType: 'Flight + Ground Transfer',
  },
} as unknown as ParsedTripPlan;

describe('TripOverview', () => {
  it('renders budget items as a readable structured list', () => {
    render(<TripOverview plan={plan} />);

    expect(screen.getByText('Per person: AUD 1,857.50')).toBeTruthy();
    expect(screen.getByText('Flights')).toBeTruthy();
    expect(screen.getByText('AUD 975')).toBeTruthy();
    expect(screen.getByText('Stays')).toBeTruthy();
    expect(screen.getByText('AUD 262.5')).toBeTruthy();
    expect(screen.getByText('Fly Sydney to Bangkok')).toBeTruthy();
  });
});

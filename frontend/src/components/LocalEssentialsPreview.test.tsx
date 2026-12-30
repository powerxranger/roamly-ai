// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { LocalEssentialsPreview } from './LocalEssentialsPreview';
import { ParsedEssentials } from '../types';

afterEach(cleanup);

const baseEssentials: ParsedEssentials = {
  phrases: [
    { local: 'Sawasdee', english: 'Hello', pronunciation: 'sa-wa-dee' },
    { local: 'Khop khun', english: 'Thank you', pronunciation: 'kop-khun' },
    { local: 'Tao rai?', english: 'How much?' },
    { local: 'Aroy', english: 'Delicious' },
  ],
  etiquette: ['Remove shoes before entering homes.', 'Return a wai greeting.'],
  souvenirs: [
    { item: 'Thai silk', whereToBuy: 'Jim Thompson' },
    { item: 'Lacquerware' },
    { item: 'Thai tea' },
    { item: 'Handwoven bag' },
    { item: 'Dried mango' },
  ],
  cash: {
    currency: 'Thai baht (THB)',
    dailyRange: 'THB 500 - 1,000',
    cardAcceptance: 'Cards work in malls; carry cash for markets and street food.',
    notes: [],
  },
  connectivity: { usefulApps: [] },
  safety: [],
  emergency: [
    { label: 'Police', number: '191' },
    { label: 'Ambulance', number: '1669' },
  ],
};

describe('LocalEssentialsPreview', () => {
  it('collates multiple entries into one card per category', () => {
    const onOpen = vi.fn();
    render(<LocalEssentialsPreview essentials={baseEssentials} onOpen={onOpen} />);

    expect(screen.getAllByText('Say it')).toHaveLength(1);
    expect(screen.getByText('Sawasdee')).toBeTruthy();
    expect(screen.getByText('Khop khun')).toBeTruthy();
    expect(screen.getByText('Tao rai?')).toBeTruthy();
    expect(screen.queryByText('Aroy')).toBeNull();

    expect(screen.getAllByText('Bring home')).toHaveLength(1);
    expect(screen.getByText('Thai silk')).toBeTruthy();
    expect(screen.getByText('Handwoven bag')).toBeTruthy();
    expect(screen.getByText('+1 more')).toBeTruthy();

    expect(screen.getAllByText('Daily cash')).toHaveLength(1);
    expect(screen.getByText('THB 500 - 1,000')).toBeTruthy();
    expect(screen.getByText('Thai baht (THB)')).toBeTruthy();
    expect(screen.getByText(/Cards work in malls/)).toBeTruthy();

    expect(screen.getAllByText('Emergency')).toHaveLength(1);
    expect(screen.getByText('Police')).toBeTruthy();
    expect(screen.getByText('191')).toBeTruthy();
    expect(screen.getByText('Ambulance')).toBeTruthy();
    expect(screen.getByText('1669')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: /open local guide/i }));
    expect(onOpen).toHaveBeenCalledTimes(1);
  });

  it('uses a collated etiquette card when phrases are absent', () => {
    render(
      <LocalEssentialsPreview
        essentials={{ ...baseEssentials, phrases: [] }}
      />
    );

    expect(screen.queryByText('Say it')).toBeNull();
    expect(screen.getAllByText('Etiquette')).toHaveLength(1);
    expect(screen.getByText(/Remove shoes/)).toBeTruthy();
    expect(screen.getByText(/Return a wai/)).toBeTruthy();
  });
});

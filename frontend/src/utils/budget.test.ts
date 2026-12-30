import { describe, expect, it } from 'vitest';
import { formatBudgetLabel, splitBudgetSummary } from './budget';

describe('splitBudgetSummary', () => {
  it('splits a total and itemized breakdown around the equals sign', () => {
    expect(
      splitBudgetSummary(
        'Total for 2: ₹28,000 = round-trip trains ₹5,000 + stays ₹16,950 + food ₹3,600 + local transport ₹1,200 + buffer ₹1,250'
      )
    ).toEqual({
      total: 'Total for 2: ₹28,000',
      breakdown:
        'Round-trip trains ₹5,000 + Stays ₹16,950 + Food ₹3,600 + Local transport ₹1,200 + Buffer ₹1,250',
    });
  });

  it('keeps simple totals unchanged', () => {
    expect(splitBudgetSummary('₹3,20,000 - ₹4,50,000')).toEqual({
      total: '₹3,20,000 - ₹4,50,000',
    });
  });

  it('normalizes whitespace and handles missing values', () => {
    expect(splitBudgetSummary('  Total   for 2:  $2,600 =  flights $1,150 + stays $900  ')).toEqual({
      total: 'Total for 2: $2,600',
      breakdown: 'Flights $1,150 + Stays $900',
    });
    expect(splitBudgetSummary('')).toEqual({ total: '' });
    expect(splitBudgetSummary(null)).toEqual({ total: '' });
    expect(splitBudgetSummary(' = flights $100')).toEqual({ total: '= flights $100' });
  });

  it('formats structured budget items with the trip currency', () => {
    const result = splitBudgetSummary(
      'Total for 2: ₹38,000 = round-trip train ₹7,000 + stays ₹10,500 + food ₹8,000 + local transport ₹3,000 + activities ₹4,000 + buffer ₹5,500',
      [
        { category: 'transport', label: 'round-trip train', amount: 7000 },
        { category: 'stays', label: 'stays', amount: 10500 },
        { category: 'food', label: 'food', amount: 8000 },
        { category: 'local_transport', label: 'local transport', amount: 3000 },
        { category: 'activities', label: 'activities', amount: 4000 },
        { category: 'buffer', label: 'buffer', amount: 5500 },
      ],
      'INR',
    );
    expect(result.total).toBe('Total for 2: ₹38,000');
    expect(result.breakdown).toBe(
      'Round-trip train ₹7,000 · Stays ₹10,500 · Food ₹8,000 · Local transport ₹3,000 · Activities ₹4,000 · Buffer ₹5,500',
    );
    expect(result.items).toHaveLength(6);
    expect(result.items?.[1].amount).toBe('₹10,500');
  });

  it('sentence-cases labels without changing acronyms or parenthetical text', () => {
    expect(formatBudgetLabel('flights (international + domestic)')).toBe(
      'Flights (international + domestic)'
    );
    expect(formatBudgetLabel('eSIM')).toBe('eSIM');
    expect(formatBudgetLabel('Local transport')).toBe('Local transport');
  });

  it('keeps acronyms and parentheses intact in legacy breakdowns', () => {
    const result = splitBudgetSummary(
      'Total for 1 traveler: AUD 1,637.50 = flights (international + domestic) AUD 725 + eSIM AUD 20'
    );
    expect(result.breakdown).toBe(
      'Flights (international + domestic) AUD 725 + eSIM AUD 20'
    );
  });

  it('uses code prefixes for non-symbol currencies', () => {
    const result = splitBudgetSummary(
      'Per person: AUD 1,200 = flights AUD 900 + stays AUD 300',
      [
        { category: 'transport', label: 'flights', amount: 900 },
        { category: 'stays', label: 'stays', amount: 300 },
      ],
      'AUD',
    );
    expect(result.total).toBe('Per person: AUD 1,200');
    expect(result.breakdown).toBe('Flights AUD 900 · Stays AUD 300');
  });
});

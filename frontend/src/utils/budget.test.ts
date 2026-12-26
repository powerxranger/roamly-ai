import { describe, expect, it } from 'vitest';
import { splitBudgetSummary } from './budget';

describe('splitBudgetSummary', () => {
  it('splits a total and itemized breakdown around the equals sign', () => {
    expect(
      splitBudgetSummary(
        'Total for 2: ₹28,000 = round-trip trains ₹5,000 + stays ₹16,950 + food ₹3,600 + local transport ₹1,200 + buffer ₹1,250'
      )
    ).toEqual({
      total: 'Total for 2: ₹28,000',
      breakdown:
        'round-trip trains ₹5,000 + stays ₹16,950 + food ₹3,600 + local transport ₹1,200 + buffer ₹1,250',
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
      breakdown: 'flights $1,150 + stays $900',
    });
    expect(splitBudgetSummary('')).toEqual({ total: '' });
    expect(splitBudgetSummary(null)).toEqual({ total: '' });
    expect(splitBudgetSummary(' = flights $100')).toEqual({ total: '= flights $100' });
  });
});

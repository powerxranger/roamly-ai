import { describe, expect, it } from 'vitest';
import { formatTemperature } from './weather';

describe('formatTemperature', () => {
  it('keeps a single clean range unchanged', () => {
    expect(formatTemperature('18°C - 25°C')).toBe('18°C - 25°C');
  });

  it('keeps only the primary range and drops parenthetical labels', () => {
    expect(
      formatTemperature('5°C - 23°C (varies by season); 18°C - 23°C (monsoon)')
    ).toBe('5°C - 23°C');
  });

  it('handles empty values', () => {
    expect(formatTemperature(undefined)).toBe('');
    expect(formatTemperature('   ')).toBe('');
  });
});

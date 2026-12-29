/**
 * Legacy sanitizer only. Older saved plans stored verbose temperature labels
 * such as "5°C - 23°C (varies by season); 18°C - 23°C (monsoon)". Current
 * Weather prompts already emit one compact range; this cleans old payloads so
 * stats and cards stay scannable (seasonal nuance lives in the summary).
 */
export function formatTemperature(raw?: string | null): string {
  const text = (raw || '').replace(/\s+/g, ' ').trim();
  if (!text) return '';

  const primary = text.split(';')[0] || text;
  const cleaned = primary
    .replace(/\s*\([^)]*\)/g, '')
    .replace(/\s+/g, ' ')
    .trim();

  return cleaned || text;
}

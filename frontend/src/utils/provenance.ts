const SOURCE_LABELS: Record<string, string> = {
  openweather: 'Live forecast',
  live_search: 'Seasonal climate guidance',
  general_guidance: 'General seasonal guidance',
  model_knowledge: 'Model knowledge (no live search)',
};

export function sourceLabel(source?: string | null): string {
  return SOURCE_LABELS[(source || '').trim().toLowerCase()] || '';
}

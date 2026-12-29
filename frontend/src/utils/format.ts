/** Human place label: strip internal "(Local)" markers and normalize spacing. */
export const cleanPlaceLabel = (value?: string | null): string =>
  (value || '')
    .replace(/\s*\(local\)\s*$/i, '')
    .replace(/\s+/g, ' ')
    .trim();

/** Short display date such as "Jan 5, 2026"; returns the input if parsing fails. */
export const formatDate = (iso?: string | null): string => {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  try {
    return date.toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    });
  } catch {
    return iso;
  }
};

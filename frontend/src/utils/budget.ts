export interface BudgetSummary {
  total: string;
  breakdown?: string;
}

/**
 * Split an itinerary budget line into its headline total and optional
 * itemized breakdown. Budget strings look like:
 * "Total for 2: ₹28,000 = round-trip trains ₹5,000 + stays ₹16,950 + ..."
 */
export function splitBudgetSummary(budget?: string | null): BudgetSummary {
  const text = (budget || '').replace(/\s+/g, ' ').trim();
  if (!text) return { total: '' };

  const separator = text.indexOf('=');
  if (separator === -1) return { total: text };

  const total = text.slice(0, separator).trim();
  const breakdown = text.slice(separator + 1).trim();
  if (!total || !breakdown) return { total: text };

  return { total, breakdown };
}

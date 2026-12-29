export interface BudgetLineItem {
  category: string;
  label: string;
  amount: string;
}

export interface BudgetSummary {
  total: string;
  breakdown?: string;
  items?: BudgetLineItem[];
}

export function formatBudgetAmount(amount: number, currencyCode?: string): string {
  const code = (currencyCode || 'USD').trim().toUpperCase() || 'USD';
  const locale = code === 'INR' ? 'en-IN' : 'en-US';
  const normalizeSpaces = (value: string): string => value.replace(/\u00a0/g, ' ');
  const format = (currencyDisplay: 'narrowSymbol' | 'code'): string =>
    normalizeSpaces(
      new Intl.NumberFormat(locale, {
        style: 'currency',
        currency: code,
        currencyDisplay,
        minimumFractionDigits: 0,
        maximumFractionDigits: 2,
      }).format(amount),
    );

  try {
    const narrow = format('narrowSymbol');
    // Shared dollar symbols are ambiguous: show the ISO code for non-USD dollar currencies.
    if (code !== 'USD' && narrow.includes('$')) return format('code');
    return narrow;
  } catch {
    const numeric = new Intl.NumberFormat('en-US', {
      minimumFractionDigits: 0,
      maximumFractionDigits: 2,
    }).format(amount);
    return `${code} ${numeric}`;
  }
}

/**
 * Return the headline total and a readable breakdown. New plans carry
 * structured budget items (already reconciled by the backend); older plans
 * fall back to splitting the itemized budget string around its equals sign.
 */
export function splitBudgetSummary(
  budget?: string | null,
  items?: { category: string; label: string; amount: number }[] | null,
  currencyCode?: string | null,
): BudgetSummary {
  const text = (budget || '').replace(/\s+/g, ' ').trim();
  const structuredItems = (items || []).map((item) => ({
    category: item.category,
    label: item.label || item.category.replace(/_/g, ' '),
    amount: formatBudgetAmount(item.amount, currencyCode || undefined),
  }));

  const structuredBreakdown = structuredItems
    .map((item) => `${item.label} ${item.amount}`)
    .join(' · ');

  if (!text) {
    if (structuredItems.length === 0) return { total: '' };
    const numericTotal = (items || []).reduce((sum, item) => sum + Number(item.amount || 0), 0);
    return {
      total: formatBudgetAmount(numericTotal, currencyCode || undefined),
      breakdown: structuredBreakdown,
      items: structuredItems,
    };
  }

  const separator = text.indexOf('=');
  if (separator === -1) {
    return structuredItems.length > 0
      ? { total: text, breakdown: structuredBreakdown, items: structuredItems }
      : { total: text };
  }

  const total = text.slice(0, separator).trim();
  const breakdown = text.slice(separator + 1).trim();
  if (!total || !breakdown) {
    return structuredItems.length > 0
      ? { total: text, breakdown: structuredBreakdown, items: structuredItems }
      : { total: text };
  }

  if (structuredItems.length > 0) {
    return {
      total,
      breakdown: structuredItems.map((item) => `${item.label} ${item.amount}`).join(' · '),
      items: structuredItems,
    };
  }

  return { total, breakdown };
}

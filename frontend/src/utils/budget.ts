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

const CURRENCY_SYMBOLS: Record<string, string> = {
  USD: '$',
  GBP: '£',
  EUR: '€',
  JPY: '¥',
  INR: '₹',
};

export function formatBudgetAmount(amount: number, currencyCode?: string): string {
  const code = (currencyCode || 'USD').trim().toUpperCase() || 'USD';
  const locale = code === 'INR' ? 'en-IN' : 'en-US';
  const formatted = new Intl.NumberFormat(locale, {
    maximumFractionDigits: 2,
  }).format(amount);
  const symbol = CURRENCY_SYMBOLS[code];
  return symbol ? `${symbol}${formatted}` : `${code} ${formatted}`;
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

  if (!text) {
    if (structuredItems.length === 0) return { total: '' };
    return {
      total: structuredItems.map((item) => `${item.label} ${item.amount}`).join(' · '),
      breakdown: structuredItems.map((item) => `${item.label} ${item.amount}`).join(' · '),
      items: structuredItems,
    };
  }

  const separator = text.indexOf('=');
  if (separator === -1) {
    return structuredItems.length > 0
      ? { total: text, items: structuredItems }
      : { total: text };
  }

  const total = text.slice(0, separator).trim();
  const breakdown = text.slice(separator + 1).trim();
  if (!total || !breakdown) {
    return structuredItems.length > 0
      ? { total: text, items: structuredItems }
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

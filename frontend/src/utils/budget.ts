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

/** Sentence-case a budget component label without mangling acronyms/casing. */
export function formatBudgetLabel(label: string): string {
  const text = (label || '').replace(/\s+/g, ' ').trim();
  if (!text) return '';
  const firstWord = text.split(' ')[0];
  if (/^[a-z]/.test(text) && firstWord === firstWord.toLowerCase()) {
    return text[0].toUpperCase() + text.slice(1);
  }
  return text;
}

/** Sentence-case labels at component boundaries without changing parenthetical text. */
export function formatBudgetBreakdown(value: string): string {
  const text = (value || '').replace(/\s+/g, ' ').trim();
  if (!text) return '';
  const segments: string[] = [];
  const separators: string[] = [];
  let depth = 0;
  let start = 0;
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (char === '(') {
      depth += 1;
    } else if (char === ')') {
      depth = Math.max(0, depth - 1);
    } else if (
      depth === 0 &&
      (char === '+' || char === '\u00b7') &&
      /\s/.test(text[index - 1] || '') &&
      /\s/.test(text[index + 1] || '')
    ) {
      segments.push(text.slice(start, index - 1));
      separators.push(text.slice(index - 1, index + 2));
      start = index + 2;
    }
  }
  segments.push(text.slice(start));
  return segments
    .map((segment, index) => formatBudgetLabel(segment) + (separators[index] || ''))
    .join('');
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
    label: formatBudgetLabel(item.label || item.category.replace(/_/g, ' ')),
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
  const breakdown = formatBudgetBreakdown(text.slice(separator + 1));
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

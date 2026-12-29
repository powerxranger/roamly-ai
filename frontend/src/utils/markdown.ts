/**
 * Small, dependency-free markdown renderer for model output.
 *
 * The agents return prose with light markdown (bold, italics, lists, the odd
 * link or table). We deliberately keep this narrow instead of pulling in a full
 * markdown library: the output shape is known, and rendering it ourselves keeps
 * the bundle small.
 */

const escapeHtml = (value: string): string =>
  value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');

const isSafeHref = (href: string): boolean => {
  const value = href.trim();
  if (value.startsWith('//')) return false;
  return /^(https?:\/\/|mailto:|\/|#)/i.test(value);
};

/** Render the inline formatting used inside a single block of text. */
export function formatInlineMarkdown(text: string): string {
  if (!text) return '';

  // Pull inline code out first so bold/italic markers inside it stay literal.
  const codeSnippets: string[] = [];
  let html = escapeHtml(text).replace(/`([^`]+)`/g, (_match, code: string) => {
    codeSnippets.push(code);
    return `\u0000${codeSnippets.length - 1}\u0000`;
  });

  html = html
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_match, label: string, href: string) => {
      if (!isSafeHref(href)) return label;
      return `<a href="${href}" target="_blank" rel="noopener noreferrer" class="text-terracotta underline underline-offset-2 hover:text-[#8F371A]">${label}</a>`;
    })
    .replace(/\*\*\*([^*]+)\*\*\*/g, '<strong><em>$1</em></strong>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong class="font-semibold text-ink">$1</strong>')
    .replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, '$1<em class="text-ink/90">$2</em>')
    .replace(/~~([^~]+)~~/g, '<del class="text-muted">$1</del>');

  return html.replace(/\u0000(\d+)\u0000/g, (_match, index: string) =>
    `<code class="rounded border border-line bg-[#F3E8D8] px-1.5 py-0.5 font-mono text-xs text-terracotta">${codeSnippets[Number(index)]}</code>`
  );
}

const HEADING = /^(#{1,6})\s+(.*)$/;
const LIST_ITEM = /^\s*([-*+]|\d+\.)\s+(.*)$/;
const HORIZONTAL_RULE = /^(-{3,}|\*{3,}|_{3,})$/;
const TABLE_SEPARATOR_CELL = /^:?-{2,}:?$/;

const splitTableRow = (line: string): string[] =>
  line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((cell) => cell.trim());

const isTableSeparator = (row: string[]): boolean =>
  row.length > 0 && row.every((cell) => TABLE_SEPARATOR_CELL.test(cell));

/**
 * Render block-level markdown (paragraphs, headings, lists, tables, quotes)
 * into an HTML string. Consecutive lines are joined into one paragraph rather
 * than each becoming its own paragraph, which is what made model output look
 * choppy before.
 */
export function renderMarkdownToHtml(content: string): string {
  if (!content) return '';

  const lines = content.replace(/\r\n?/g, '\n').split('\n');
  const output: string[] = [];

  let paragraph: string[] = [];
  let listType: 'ul' | 'ol' | null = null;
  let quoteLines: string[] = [];
  let tableRows: string[][] | null = null;

  const flushParagraph = () => {
    if (paragraph.length === 0) return;

    let html = '';
    paragraph.forEach((line, index) => {
      const hardBreak = / {2,}$/.test(line.replace(/\t/g, '  '));
      if (index > 0) html += ' ';
      html += formatInlineMarkdown(line.trim());
      if (hardBreak) html += '<br />';
    });

    output.push(`<p class="leading-relaxed">${html}</p>`);
    paragraph = [];
  };

  const flushList = () => {
    if (!listType) return;
    output.push(listType === 'ul' ? '</ul>' : '</ol>');
    listType = null;
  };

  const flushQuote = () => {
    if (quoteLines.length === 0) return;
    output.push(
      `<blockquote class="my-2 rounded-r-lg border-l-4 border-terracotta bg-terracotta/5 px-4 py-2 text-sm italic text-muted">${quoteLines
        .map((line) => formatInlineMarkdown(line.trim()))
        .join('<br />')}</blockquote>`
    );
    quoteLines = [];
  };

  const flushTable = () => {
    if (!tableRows) return;

    const rows = tableRows.filter((row) => !isTableSeparator(row));
    tableRows = null;

    if (rows.length === 0) return;

    const [header, ...body] = rows;
    const headerHtml = header
      .map(
        (cell) =>
          `<th class="border border-line bg-[#F3E8D8] px-3 py-2 text-left text-xs font-semibold text-ink">${formatInlineMarkdown(cell)}</th>`
      )
      .join('');

    const bodyHtml = body
      .map((row) => {
        const cells = header
          .map(
            (_unused, index) =>
              `<td class="border border-line bg-paper px-3 py-2 text-xs text-ink/90">${formatInlineMarkdown(row[index] ?? '')}</td>`
          )
          .join('');
        return `<tr>${cells}</tr>`;
      })
      .join('');

    output.push(
      `<div class="my-3 overflow-x-auto"><table class="w-full border-collapse border border-line text-sm"><thead><tr>${headerHtml}</tr></thead><tbody>${bodyHtml}</tbody></table></div>`
    );
  };

  const flushAll = () => {
    flushParagraph();
    flushList();
    flushQuote();
    flushTable();
  };

  for (const rawLine of lines) {
    const line = rawLine.replace(/\t/g, '  ');
    const trimmed = line.trim();

    // Tables: collect consecutive pipe rows, then flush as a table.
    if (trimmed.startsWith('|')) {
      flushParagraph();
      flushList();
      flushQuote();
      tableRows = tableRows || [];
      tableRows.push(splitTableRow(trimmed));
      continue;
    }
    if (tableRows) flushTable();

    if (!trimmed) {
      flushParagraph();
      flushList();
      flushQuote();
      continue;
    }

    if (HORIZONTAL_RULE.test(trimmed)) {
      flushParagraph();
      flushList();
      flushQuote();
      output.push('<hr class="my-4 border-line" />');
      continue;
    }

    const heading = trimmed.match(HEADING);
    if (heading) {
      flushParagraph();
      flushList();
      flushQuote();
      const level = heading[1].length;
      const headingClass =
        level <= 2
          ? 'mt-6 mb-3 pb-1 text-lg font-bold text-ink border-b border-line'
          : level === 3
            ? 'mt-5 mb-2 text-base font-bold text-terracotta'
            : 'mt-4 mb-2 text-sm font-bold text-ink';
      output.push(`<h${level} class="${headingClass}">${formatInlineMarkdown(heading[2])}</h${level}>`);
      continue;
    }

    if (trimmed.startsWith('>')) {
      flushParagraph();
      flushList();
      quoteLines.push(trimmed.replace(/^>\s?/, ''));
      continue;
    }
    flushQuote();

    const listItem = line.match(LIST_ITEM);
    if (listItem) {
      flushParagraph();
      const ordered = /^\d+\.$/.test(listItem[1]);
      const wanted = ordered ? 'ol' : 'ul';
      if (listType !== wanted) {
        flushList();
        output.push(
          wanted === 'ul'
            ? '<ul class="my-2 list-disc list-inside space-y-1">'
            : '<ol class="my-2 list-decimal list-inside space-y-1">'
        );
        listType = wanted;
      }
      output.push(`<li class="leading-relaxed">${formatInlineMarkdown(listItem[2])}</li>`);
      continue;
    }

    // An indented line directly after a list item is a continuation of that item.
    if (listType && /^\s{2,}\S/.test(line)) {
      const lastIndex = output.length - 1;
      output[lastIndex] = output[lastIndex].replace(
        /<\/li>$/,
        ` ${formatInlineMarkdown(trimmed)}</li>`
      );
      continue;
    }

    flushList();
    paragraph.push(trimmed);
  }

  flushAll();

  return output.join('\n');
}

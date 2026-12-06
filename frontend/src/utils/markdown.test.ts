import { describe, expect, it } from 'vitest';

import { formatInlineMarkdown, renderMarkdownToHtml } from './markdown';

describe('formatInlineMarkdown', () => {
  it('renders bold and italics instead of literal markers', () => {
    const html = formatInlineMarkdown('Book the **JR Pass** and *arrive early*.');
    expect(html).toContain('<strong class="font-semibold text-ink">JR Pass</strong>');
    expect(html).toContain('<em class="text-ink/90">arrive early</em>');
    expect(html).not.toContain('**');
  });

  it('keeps markdown characters inside inline code literal', () => {
    const html = formatInlineMarkdown('Use `**not bold**` here.');
    expect(html).toContain('**not bold**');
    expect(html).not.toContain('<strong>');
  });

  it('escapes raw HTML from model output', () => {
    const html = formatInlineMarkdown('<script>alert(1)</script>');
    expect(html).not.toContain('<script>');
    expect(html).toContain('&lt;script&gt;');
  });

  it('only links safe protocols', () => {
    expect(formatInlineMarkdown('[site](https://example.com)')).toContain('href="https://example.com"');
    expect(formatInlineMarkdown('[bad](javascript:alert(1))')).not.toContain('href=');
  });
});

describe('renderMarkdownToHtml', () => {
  it('keeps two paragraphs separated by a blank line', () => {
    const html = renderMarkdownToHtml('First paragraph.\n\nSecond paragraph.');
    expect(html.match(/<p /g)).toHaveLength(2);
    expect(html).toContain('First paragraph.');
    expect(html).toContain('Second paragraph.');
  });

  it('joins consecutive lines into one paragraph', () => {
    const html = renderMarkdownToHtml('A sentence that wraps\nonto the next line.');
    expect(html.match(/<p /g)).toHaveLength(1);
    expect(html).toContain('A sentence that wraps onto the next line.');
  });

  it('renders headings, lists and horizontal rules', () => {
    const html = renderMarkdownToHtml('## Plan\n\n- One\n- Two\n\n---');
    expect(html).toContain('<h2');
    expect(html).toContain('<ul');
    expect(html.match(/<li /g)).toHaveLength(2);
    expect(html).toContain('<hr');
  });

  it('parses a markdown table and drops the separator row', () => {
    const html = renderMarkdownToHtml('| City | Days |\n| --- | --- |\n| Tokyo | 4 |\n| Kyoto | 3 |');
    expect(html).toContain('<table');
    expect(html).toContain('<th');
    expect(html.match(/<tr>/g)).toHaveLength(3);
    expect(html).not.toContain('---');
  });

  it('parses tables without a trailing pipe', () => {
    const html = renderMarkdownToHtml('| City | Days\n| --- | ---\n| Tokyo | 4');
    expect(html).toContain('<table');
    expect(html).toContain('Tokyo');
    expect(html.match(/<tr>/g)).toHaveLength(2);
  });

  it('renders blockquotes', () => {
    const html = renderMarkdownToHtml('> Bring a light jacket.');
    expect(html).toContain('<blockquote');
    expect(html).toContain('Bring a light jacket.');
  });
});

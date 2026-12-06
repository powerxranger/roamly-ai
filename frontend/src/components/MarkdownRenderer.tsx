import React, { useMemo } from 'react';
import { formatInlineMarkdown, renderMarkdownToHtml } from '../utils/markdown';

interface MarkdownRendererProps {
  content: string;
  className?: string;
  /** Tighter type and spacing, for summaries tucked into cards. */
  compact?: boolean;
}

export const MarkdownRenderer: React.FC<MarkdownRendererProps> = ({
  content,
  className = '',
  compact = false,
}) => {
  const renderedHtml = useMemo(() => renderMarkdownToHtml(content), [content]);

  return (
    <div
      className={`markdown-content ${compact ? 'markdown-content--compact' : ''} ${className}`.trim()}
      dangerouslySetInnerHTML={{ __html: renderedHtml }}
    />
  );
};

interface InlineMarkdownProps {
  content?: string | null;
  className?: string;
}

/**
 * Inline-only markdown (bold, italics, links, code) for fields that already
 * live inside a paragraph, so we never nest block elements inside a <p>.
 */
export const InlineMarkdown: React.FC<InlineMarkdownProps> = ({ content, className }) => {
  const renderedHtml = useMemo(() => formatInlineMarkdown(content || ''), [content]);

  if (!content) return null;

  return <span className={className} dangerouslySetInnerHTML={{ __html: renderedHtml }} />;
};

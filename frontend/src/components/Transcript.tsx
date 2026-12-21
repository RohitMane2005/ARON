import { useEffect, useRef, useMemo } from 'react';
import type { ChatMessage } from '../lib/types';

interface Props {
  messages: ChatMessage[];
}

/**
 * Lightweight inline markdown → HTML converter.
 *
 * Supports: **bold**, *italic*, `inline code`, ```code blocks```,
 * - bullet lists, 1. ordered lists, [links](url), ### headings
 *
 * No external dependencies — keeps the bundle small.
 */
function renderMarkdown(text: string): string {
  if (!text) return '';

  // Escape HTML entities first
  let html = text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');

  // Code blocks: ```lang\n...\n```
  html = html.replace(/```(\w*)\n([\s\S]*?)```/g, (_match, lang, code) => {
    const langLabel = lang ? `<span class="code-lang">${lang}</span>` : '';
    return `<div class="code-block">${langLabel}<pre><code>${code.trimEnd()}</code></pre></div>`;
  });

  // Inline code: `...`
  html = html.replace(/`([^`\n]+)`/g, '<code class="inline-code">$1</code>');

  // Bold: **...**
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');

  // Italic: *...*
  html = html.replace(/(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)/g, '<em>$1</em>');

  // Links: [text](url)
  html = html.replace(
    /\[([^\]]+)\]\(([^)]+)\)/g,
    '<a href="$2" target="_blank" rel="noopener noreferrer" class="md-link">$1</a>'
  );

  // Split into lines for block-level processing
  const lines = html.split('\n');
  const result: string[] = [];
  let inList = false;
  let listType: 'ul' | 'ol' = 'ul';

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const bulletMatch = line.match(/^(\s*)[-*]\s+(.*)/);
    const orderedMatch = line.match(/^(\s*)\d+\.\s+(.*)/);
    const headingMatch = line.match(/^(#{1,4})\s+(.*)/);

    if (bulletMatch || orderedMatch) {
      const newType = bulletMatch ? 'ul' : 'ol';
      const content = bulletMatch ? bulletMatch[2] : orderedMatch![2];
      if (!inList || listType !== newType) {
        if (inList) result.push(`</${listType}>`);
        listType = newType;
        result.push(`<${listType} class="md-list">`);
        inList = true;
      }
      result.push(`<li>${content}</li>`);
    } else {
      if (inList) {
        result.push(`</${listType}>`);
        inList = false;
      }
      if (headingMatch) {
        const level = headingMatch[1].length;
        result.push(`<h${level} class="md-heading">${headingMatch[2]}</h${level}>`);
      } else if (line.trim() === '') {
        result.push('<br/>');
      } else {
        result.push(`<p class="md-paragraph">${line}</p>`);
      }
    }
  }
  if (inList) result.push(`</${listType}>`);

  return result.join('');
}

export function Transcript({ messages }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const recent = messages.slice(-30);

  // Auto-scroll to bottom on new messages or streaming updates
  useEffect(() => {
    if (containerRef.current) {
      containerRef.current.scrollTop = containerRef.current.scrollHeight;
    }
  }, [messages]);

  if (recent.length === 0) {
    return (
      <div className="transcript-empty">
        <span className="transcript-hint">System ready. Speak or enter a command below.</span>
      </div>
    );
  }

  return (
    <div className="transcript-panel" ref={containerRef}>
      {recent.map((msg) => (
        <TranscriptMessage key={msg.id} message={msg} />
      ))}
    </div>
  );
}

function TranscriptMessage({ message }: { message: ChatMessage }) {
  const renderedContent = useMemo(
    () => renderMarkdown(message.content),
    [message.content]
  );

  return (
    <div className={`transcript-line ${message.role}`}>
      <div className="transcript-header">
        <span className={`transcript-role ${message.role}`}>
          {message.role === 'user' ? 'YOU' : 'ARON'}
        </span>
        <span className="transcript-time">
          {new Date(message.timestamp).toLocaleTimeString([], {
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
          })}
        </span>
      </div>
      <div
        className={`transcript-content markdown-content ${message.isStreaming ? 'streaming' : ''}`}
        dangerouslySetInnerHTML={{ __html: renderedContent }}
      />
      {message.isStreaming && <span className="streaming-cursor" />}
    </div>
  );
}

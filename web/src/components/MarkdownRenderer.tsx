import { memo, useEffect, useRef, useState, type ReactNode } from 'react';
import ReactMarkdown, { defaultUrlTransform } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import rehypeHighlight from 'rehype-highlight';
import { t, useLocale } from '@/i18n';
import styles from './MarkdownRenderer.module.css';

function safeUrlTransform(url: string, key: string): string {
  if (key === 'src' && url.startsWith('blob:')) {
    return url;
  }
  return defaultUrlTransform(url);
}

export function closeOpenCodeFence(text: string): string {
  let openFence: string | undefined;
  for (const line of text.split('\n')) {
    if (!openFence) {
      const openMatch = line.match(/^\s*(`{3,}|~{3,})/);
      if (openMatch) {
        openFence = openMatch[1][0].repeat(openMatch[1].length);
      }
      continue;
    }
    const closeMatch = line.match(/^\s*(`{3,}|~{3,})\s*$/);
    if (closeMatch && closeMatch[1][0] === openFence[0] && closeMatch[1].length >= openFence.length) {
      openFence = undefined;
    }
  }
  return openFence ? `${text}\n${openFence}` : text;
}

interface Props {
  content?: unknown;
  children?: unknown;
  className?: string;
  preserveWhitespace?: boolean;
  compact?: boolean;
}
const REMARK_PLUGINS = [remarkGfm];
const REHYPE_PLUGINS: import('unified').Pluggable[] = [[rehypeHighlight, { detect: false, ignoreMissing: true }]];

export function truncateMarkdown(content: unknown, maxLength: number): string {
  const text = typeof content === 'string' ? content : '';
  const limit = Math.max(0, Math.floor(maxLength));
  const characters = Array.from(text);
  if (characters.length <= limit) return text;
  const truncated = `${characters.slice(0, limit).join('')}…`;
  return closeOpenCodeFence(truncated);
}
function CodeBlock({ children }: { children?: ReactNode }) {
  const ref = useRef<HTMLPreElement>(null);
  const timer = useRef<number | undefined>(undefined);
  const [copied, setCopied] = useState(false);
  useEffect(() => () => { window.clearTimeout(timer.current); }, []);
  const code = Array.isArray(children) ? children[0] : children;
  const className = (code as React.ReactElement<{ className?: string }> | undefined)?.props?.className;
  const language = className?.match(/language-([\w-]+)/)?.[1];
  return <div className={styles.codeBlock}>
    {language ? <div className={styles.language}>{language}</div> : null}
    <button type="button" className={styles.copyBtn} aria-label={t('复制代码')} onClick={async () => {
      try {
        await navigator.clipboard.writeText(ref.current?.querySelector('code')?.textContent ?? '');
        setCopied(true);
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => setCopied(false), 1500);
      } catch { /* clipboard unavailable */ }
    }}>{copied ? t('已复制') : t('复制')}</button>
    <pre ref={ref}>{children}</pre>
  </div>;
}

const MARKDOWN_COMPONENTS = {
  a: ({ href, children: linkChildren }: { href?: string; children?: ReactNode }) => {
    let safeHref: string | undefined;
    try {
      const parsed = new URL(href ?? '');
      if (['http:', 'https:', 'mailto:'].includes(parsed.protocol)) safeHref = href;
    } catch { /* invalid URL */ }
    return <a href={safeHref} target="_blank" rel="noopener noreferrer">{linkChildren}</a>;
  },
  pre: CodeBlock,
  table: ({ children: tableChildren }: { children?: ReactNode }) => (
    <div className={styles.tableScroll}><table className="markdownTable">{tableChildren}</table></div>
  ),
};

function MarkdownRendererComponent({ content, children, className, preserveWhitespace = false, compact = false }: Props) {
  useLocale();
  const source = typeof content === 'string' ? content : typeof children === 'string' ? children : '';
  return <div className={`${styles.markdown} ${preserveWhitespace ? styles.preserveWhitespace : ''} ${compact ? styles.compact : ''} ${className ?? ''}`}>
    <ReactMarkdown
      remarkPlugins={REMARK_PLUGINS}
      rehypePlugins={REHYPE_PLUGINS}
      urlTransform={safeUrlTransform}
      components={MARKDOWN_COMPONENTS}
    >{source}</ReactMarkdown>
  </div>;
}

export default memo(MarkdownRendererComponent);

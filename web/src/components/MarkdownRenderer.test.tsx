/** @vitest-environment jsdom */
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, describe, expect, it } from 'vitest';
import MarkdownRenderer, { truncateMarkdown } from './MarkdownRenderer';

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
let root: Root | undefined;
let container: HTMLDivElement | undefined;

afterEach(() => {
  act(() => root?.unmount());
  root = undefined;
  container?.remove();
  container = undefined;
});

function render(content: unknown) {
  container = document.createElement('div');
  document.body.append(container);
  root = createRoot(container);
  act(() => root?.render(<MarkdownRenderer content={content} />));
  return container;
}

describe('MarkdownRenderer', () => {
  it('renders safe links and blocks unsupported protocols', () => {
    const view = render('[web](https://example.com) [mail](mailto:a@example.com) [unsafe](javascript:alert(1))');
    const links = [...view.querySelectorAll('a')];
    expect(links.map((link) => link.getAttribute('href'))).toEqual(['https://example.com', 'mailto:a@example.com', null]);
    expect(links.every((link) => link.target === '_blank' && link.rel === 'noopener noreferrer')).toBe(true);
  });

  it('wraps GFM tables in a horizontal scrolling container', () => {
    const view = render('| A | B |\n| --- | --- |\n| one | two |');
    const table = view.querySelector('table');
    expect(table).not.toBeNull();
    expect(table?.parentElement?.className).toContain('tableScroll');
  });

  it('preserves blob: image sources while still blocking unsafe link protocols', () => {
    const view = render('![diagram](blob:http://localhost:5173/abc-123) [bad](blob:http://localhost:5173/abc-123)');
    const img = view.querySelector('img');
    const link = view.querySelector('a');
    expect(img?.getAttribute('src')).toBe('blob:http://localhost:5173/abc-123');
    expect(link?.getAttribute('href')).toBeNull();
  });

  it('closes an unclosed code fence when truncating markdown', () => {
    expect(truncateMarkdown('before\n```ts\nconst x = 1;', 18)).toBe('before\n```ts\nconst…\n```');
    expect(truncateMarkdown(null, 10)).toBe('');
  });
});

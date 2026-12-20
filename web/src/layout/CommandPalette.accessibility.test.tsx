// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import CommandPalette from './CommandPalette';

vi.mock('@/features/companionPersona/useCompanionName', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/companionPersona/useCompanionName')>()),
  useCompanionName: () => '小羊',
}));

(globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | undefined;
let container: HTMLDivElement | undefined;
const scrollIntoView = vi.fn();

beforeEach(() => {
  const getComputedStyle = window.getComputedStyle.bind(window);
  vi.spyOn(window, 'getComputedStyle').mockImplementation((element) => getComputedStyle(element));
  Object.defineProperty(Element.prototype, 'scrollIntoView', {
    configurable: true,
    value: scrollIntoView,
  });
  scrollIntoView.mockReset();
  window.matchMedia = vi.fn().mockReturnValue({
    matches: false,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  });
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root?.unmount());
  container?.remove();
  document.querySelectorAll('.ant-modal-root').forEach((node) => node.remove());
  vi.restoreAllMocks();
});

describe('CommandPalette accessibility', () => {
  function renderPalette(open = true, onNavigate = vi.fn(), onClose = vi.fn()) {
    act(() => root?.render(
      <CommandPalette
        open={open}
        applications={[]}
        pipelineActions={[]}
        onClose={onClose}
        onNavigate={onNavigate}
        onOpenDetail={vi.fn()}
        onAddApplication={vi.fn()}
        onOpenResume={vi.fn()}
        onOpenChat={vi.fn()}
        onOpenSettings={vi.fn()}
        onRunPipelineAction={vi.fn()}
      />,
    ));

    return document.querySelector('[role="combobox"]') as HTMLInputElement;
  }

  it('uses the same companion name as the workspace', () => {
    renderPalette();
    expect(document.getElementById('command-palette-option-haru')?.textContent).toContain('问小羊');
  });

  it.each([
    ['刷题', 'questions'], ['我的经历', 'reviews'], ['参考知识', 'knowledge'],
    ['今日待办', 'reminders'], ['今日提醒', 'reminders'],
  ])('opens one destination for %s', (label, view) => {
    const navigate = vi.fn();
    const input = renderPalette(true, navigate);
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, label);
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    expect(document.querySelectorAll('[role="option"]')).toHaveLength(1);
    act(() => input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })));
    expect(navigate.mock.calls).toEqual([[view]]);
  });

  it('leaves candidate selection to the IME', () => {
    const close = vi.fn();
    const input = renderPalette(true, vi.fn(), close);
    const first = input.getAttribute('aria-activedescendant');
    for (const key of ['ArrowDown', 'Enter']) {
      act(() => input.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, isComposing: true })));
    }
    expect(close).not.toHaveBeenCalled();
    expect(input.getAttribute('aria-activedescendant')).toBe(first);
    act(() => input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })));
    expect(close).toHaveBeenCalledTimes(1);
  });

  it('focuses search again after reopening', () => {
    const input = renderPalette();
    renderPalette(false);
    input.blur();
    expect(renderPalette()).toBe(document.activeElement);
  });

  it('announces the active option while keyboard navigation moves through results', () => {
    renderPalette();
    const input = document.querySelector('[role="combobox"]') as HTMLInputElement;
    const options = [...document.querySelectorAll('[role="option"]')];
    expect(input.getAttribute('aria-controls')).toBe('command-palette-listbox');
    expect(options.length).toBeGreaterThan(1);
    expect(options[0].getAttribute('aria-selected')).toBe('true');
    expect(input.getAttribute('aria-activedescendant')).toBe(options[0].id);

    act(() => input.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true })));
    expect(options[0].getAttribute('aria-selected')).toBe('false');
    expect(options[1].getAttribute('aria-selected')).toBe('true');
    expect(input.getAttribute('aria-activedescendant')).toBe(options[1].id);
    expect(scrollIntoView).toHaveBeenLastCalledWith({ block: 'nearest' });

    for (let index = 0; index < 8; index += 1) {
      act(() => input.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true })));
    }
    expect(document.querySelector('[role="option"][aria-selected="true"]')?.id).toBe(options[9].id);
    expect(scrollIntoView).toHaveBeenLastCalledWith({ block: 'nearest' });
  });
});

// @vitest-environment jsdom
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@/features/companionPersona/useCompanionName', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/companionPersona/useCompanionName')>()),
  useCompanionName: () => '小羊',
}));

const mocks = vi.hoisted(() => ({
  useMutation: vi.fn(),
  useQuery: vi.fn(),
  useQueryClient: vi.fn(),
}));

vi.mock('@tanstack/react-query', () => ({
  keepPreviousData: Symbol('keepPreviousData'),
  useMutation: mocks.useMutation,
  useQuery: mocks.useQuery,
  useQueryClient: mocks.useQueryClient,
}));

vi.mock('@/services/chat', () => ({
  SETTINGS_QUERY_KEY: ['settings'],
  exportBackup: vi.fn(),
  getLogs: vi.fn(),
  getSettings: vi.fn(),
  getSettingsBackup: vi.fn(),
}));

// These independent cards fetch their own settings on mount.
vi.mock('@/features/companionPersona/CompanionPersonaSettings', () => ({ default: () => null }));
vi.mock('@/features/companionLife/CompanionLifeSettings', () => ({ default: () => null }));
vi.mock('./AsrSettingsCard', () => ({ default: () => null }));

const { default: SettingsView } = await import('./SettingsView');

let container: HTMLDivElement;
let root: Root;
const logsResult = {
  data: { entries: [], total: 0 },
  isError: false,
  isFetching: false,
  refetch: vi.fn(),
};

beforeEach(() => {
  (globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  Object.defineProperty(window, 'matchMedia', {
    configurable: true,
    value: vi.fn().mockReturnValue({
      matches: false,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }),
  });
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  mocks.useQueryClient.mockReturnValue({ invalidateQueries: vi.fn(), setQueryData: vi.fn() });
  mocks.useMutation.mockReturnValue({ isPending: false, mutate: vi.fn() });
  mocks.useQuery.mockImplementation(({ queryKey }: { queryKey: readonly string[] }) =>
    queryKey[0] === 'runtime-logs'
      ? logsResult
      : { data: undefined, isLoading: true },
  );
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.clearAllMocks();
});

describe('SettingsView Pilot mascot preference', () => {
  it('exposes complete local Haru appearance preferences', () => {
    const onChange = vi.fn();
    const onResetPosition = vi.fn();
    act(() => {
      root.render(
        <SettingsView
          pilotMascotVisible={false}
          onPilotMascotVisibleChange={onChange}
          pilotMascotZoom={1}
          onPilotMascotZoomChange={vi.fn()}
          pilotMascotAnimationLevel="minimal"
          onPilotMascotAnimationLevelChange={vi.fn()}
          onPilotMascotResetPosition={onResetPosition}
          systemReducedMotion
        />,
      );
    });
    expect(container.textContent).not.toContain('Live2D');
    const toggle = container.querySelector<HTMLElement>('[aria-label="显示小羊"]');
    expect(toggle).not.toBeNull();
    act(() => toggle!.click());
    expect(onChange).toHaveBeenCalledWith(true, expect.anything());
    expect(container.querySelector('[aria-label="小羊角色大小"]')).not.toBeNull();
    expect(container.querySelector('[aria-label="小羊动画级别"]')).not.toBeNull();
    expect(container.textContent).toContain('简洁');
    expect(container.textContent).toContain('系统已开启减少动态效果');
    const reset = container.querySelector<HTMLButtonElement>('[aria-label="重置小羊位置"]');
    act(() => reset?.click());
    expect(onResetPosition).toHaveBeenCalledTimes(1);
  });
});

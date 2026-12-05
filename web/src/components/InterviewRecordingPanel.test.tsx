/** @vitest-environment jsdom */
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, describe, expect, it, vi } from 'vitest';
import InterviewRecordingPanel from './InterviewRecordingPanel';
import { listRecordings } from '@/services/interviewRecordings';

vi.mock('@/services/interviewRecordings', () => ({
  createReviewDraft: vi.fn(),
  deleteRecording: vi.fn(),
  formatTranscriptForReview: vi.fn(() => ''),
  getRecordingCapability: vi.fn().mockResolvedValue({ enabled: false, reason: '' }),
  getRecording: vi.fn(),
  listRecordings: vi.fn().mockResolvedValue([]),
  startTranscription: vi.fn(),
  uploadRecording: vi.fn(),
}));
vi.mock('@/services/events', () => ({ createEvent: vi.fn() }));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
let root: Root | undefined;
let container: HTMLDivElement | undefined;

afterEach(() => {
  act(() => root?.unmount());
  root = undefined;
  container?.remove();
  container = undefined;
  vi.clearAllMocks();
});

describe('InterviewRecordingPanel', () => {
  it('opens the file chooser from the upload button', async () => {
    container = document.createElement('div');
    document.body.append(container);
    root = createRoot(container);
    await act(async () => {
      root?.render(<InterviewRecordingPanel applicationEventId={42} onFillTranscript={vi.fn()} />);
      await Promise.resolve();
    });
    expect(listRecordings).toHaveBeenCalledWith(42);
    const fileInput = container.querySelector<HTMLInputElement>('input[type="file"]')!;
    const click = vi.spyOn(fileInput, 'click').mockImplementation(() => undefined);
    await act(async () => {
      [...container!.querySelectorAll('button')].find((button) => button.textContent?.includes('上传录音'))!.click();
    });
    expect(click).toHaveBeenCalledOnce();
  });
});

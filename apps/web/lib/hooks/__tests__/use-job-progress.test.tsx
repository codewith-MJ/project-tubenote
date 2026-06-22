import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { messageForJobError } from "@/lib/api/error-messages";
import * as jobStream from "@/lib/api/job-stream";
import type { JobStreamHandlers } from "@/lib/api/job-stream";
import type { JobInfo } from "@/lib/api/videos";
import { useJobProgress } from "@/lib/hooks/use-job-progress";

const useSessionMock = vi.fn();
vi.mock("@/lib/hooks/use-session", () => ({
  useSession: () => useSessionMock(),
}));

function makeJob(overrides: Partial<JobInfo> = {}): JobInfo {
  return {
    job_id: "job-1",
    status: "running",
    stage: "transcript_fetch",
    stage_index: 0,
    total_stages: 3,
    error: null,
    ...overrides,
  };
}

type Captured = { handlers: JobStreamHandlers; signal?: AbortSignal };

// streamJobProgress 를 "열린 스트림"으로 모킹: handlers·signal 을 잡아두고
// 영원히 resolve 되지 않는 promise 를 돌려 구독이 살아있는 상태를 흉내낸다.
function mockOpenStream(): { current: Captured | null } {
  const ref: { current: Captured | null } = { current: null };
  vi.spyOn(jobStream, "streamJobProgress").mockImplementation(
    async (_token, _jobId, handlers, signal) => {
      ref.current = { handlers, signal };
      return new Promise<void>(() => {});
    },
  );
  return ref;
}

beforeEach(() => {
  useSessionMock.mockReturnValue({
    session: { access_token: "tok" },
    user: null,
    isLoading: false,
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe("useJobProgress", () => {
  it("running job 이면 SSE 구독 시작", () => {
    const ref = mockOpenStream();
    renderHook(() => useJobProgress(makeJob(), { onCompleted: vi.fn() }));
    expect(jobStream.streamJobProgress).toHaveBeenCalledTimes(1);
    expect(ref.current?.handlers).toBeDefined();
  });

  it.each(["completed", "failed"] as const)("%s job 은 구독 안 함", (status) => {
    mockOpenStream();
    renderHook(() => useJobProgress(makeJob({ status }), { onCompleted: vi.fn() }));
    expect(jobStream.streamJobProgress).not.toHaveBeenCalled();
  });

  it("job 이 null 이면 구독 안 함", () => {
    mockOpenStream();
    renderHook(() => useJobProgress(null, { onCompleted: vi.fn() }));
    expect(jobStream.streamJobProgress).not.toHaveBeenCalled();
  });

  it("onStage → liveStage 갱신", () => {
    const ref = mockOpenStream();
    const { result } = renderHook(() =>
      useJobProgress(makeJob(), { onCompleted: vi.fn() }),
    );
    act(() =>
      ref.current?.handlers.onStage({
        stage: "chunking",
        stage_index: 2,
        total_stages: 3,
      }),
    );
    expect(result.current.liveStage).toEqual({
      stage: "chunking",
      stageIndex: 2,
      totalStages: 3,
    });
  });

  it("onCompleted → 주입된 콜백 호출", () => {
    const ref = mockOpenStream();
    const onCompleted = vi.fn();
    renderHook(() => useJobProgress(makeJob(), { onCompleted }));
    act(() =>
      ref.current?.handlers.onCompleted({ job_id: "job-1", indexed_at: null }),
    );
    expect(onCompleted).toHaveBeenCalledTimes(1);
  });

  it("onError → failed + error_code 로 도출한 한국어 메시지(영어 원문 아님)", () => {
    const ref = mockOpenStream();
    const { result } = renderHook(() =>
      useJobProgress(makeJob(), { onCompleted: vi.fn() }),
    );
    act(() =>
      ref.current?.handlers.onError({
        error_code: "no_transcript",
        // 백엔드 원문(영어 가정) — 화면엔 이게 아니라 error_code 도출값이 떠야 한다.
        message: "RAW_IGNORED",
        retryable: false,
      }),
    );
    expect(result.current.failed).toBe(true);
    expect(result.current.errorMessage).toBe(messageForJobError("no_transcript"));
    expect(result.current.errorMessage).not.toBe("RAW_IGNORED");
  });

  it("onError → 주입된 onFailed 콜백 호출", () => {
    const ref = mockOpenStream();
    const onFailed = vi.fn();
    renderHook(() =>
      useJobProgress(makeJob(), { onCompleted: vi.fn(), onFailed }),
    );
    act(() =>
      ref.current?.handlers.onError({
        error_code: "no_transcript",
        message: "RAW_IGNORED",
        retryable: false,
      }),
    );
    expect(onFailed).toHaveBeenCalledTimes(1);
  });

  it("연결 에러 → onCompleted(refetch) 1회로 동기화", async () => {
    vi.spyOn(jobStream, "streamJobProgress").mockRejectedValue(
      new Error("network down"),
    );
    const onCompleted = vi.fn();
    renderHook(() => useJobProgress(makeJob(), { onCompleted }));
    await waitFor(() => expect(onCompleted).toHaveBeenCalledTimes(1));
  });

  it("언마운트 시 구독 abort", () => {
    const ref = mockOpenStream();
    const { unmount } = renderHook(() =>
      useJobProgress(makeJob(), { onCompleted: vi.fn() }),
    );
    expect(ref.current?.signal?.aborted).toBe(false);
    unmount();
    expect(ref.current?.signal?.aborted).toBe(true);
  });
});

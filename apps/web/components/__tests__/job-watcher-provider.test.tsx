import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  renderHook,
  waitFor,
} from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { toast } from "sonner";

import {
  JobWatcherProvider,
  useJobWatcher,
} from "@/components/job-watcher-provider";
import * as jobStream from "@/lib/api/job-stream";
import type { JobStreamHandlers } from "@/lib/api/job-stream";
import type { LibraryItem } from "@/lib/api/videos";
import { LIBRARY_QUERY_KEY } from "@/lib/hooks/use-library";
import { videoDetailQueryKey } from "@/lib/hooks/use-video-detail";

const useSessionMock = vi.fn();
vi.mock("@/lib/hooks/use-session", () => ({
  useSession: () => useSessionMock(),
}));

// 목록은 가변 변수로 주입한다 — rerender 사이에 바꿔 stale/재인덱싱/완료 시나리오를 흉내낸다.
let currentItems: LibraryItem[] = [];
vi.mock("@/lib/hooks/library-context", () => ({
  useLibraryContext: () => ({ items: currentItems }),
}));

// 현재 경로도 가변 변수로 주입해, 시나리오별로 "보고 있는 영상"을 흉내낸다.
let currentPathname = "/";
const pushMock = vi.fn();
vi.mock("next/navigation", () => ({
  usePathname: () => currentPathname,
  useRouter: () => ({ push: pushMock }),
}));

vi.mock("sonner", () => ({
  toast: { custom: vi.fn(() => "toast-id"), dismiss: vi.fn() },
}));

type Captured = { handlers: JobStreamHandlers; signal?: AbortSignal };

// streamJobProgress 를 "열린 스트림"으로 모킹: job_id 별로 handlers·signal 을 잡아두고
// 영원히 resolve 되지 않는 promise 를 돌려, 테스트가 콜백으로 완료/실패를 제어한다.
function mockOpenStreams(): Map<string, Captured> {
  const captured = new Map<string, Captured>();
  vi.spyOn(jobStream, "streamJobProgress").mockImplementation(
    async (_token, jobId, handlers, signal) => {
      captured.set(jobId, { handlers, signal });
      return new Promise<void>(() => {});
    },
  );
  return captured;
}

function makeItem(overrides: Partial<LibraryItem> = {}): LibraryItem {
  return {
    video_id: "v1",
    title: "샘플",
    indexed_at: null,
    added_at: "2026-06-05",
    status: "indexing",
    job_id: "job-1",
    ...overrides,
  };
}

function renderWatcher(client: QueryClient) {
  return renderHook(() => useJobWatcher(), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>
        <JobWatcherProvider>{children}</JobWatcherProvider>
      </QueryClientProvider>
    ),
  });
}

function makeClient(): QueryClient {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

beforeEach(() => {
  currentItems = [];
  currentPathname = "/";
  useSessionMock.mockReturnValue({
    session: { access_token: "tok", user: { id: "user-a" } },
    user: { id: "user-a" },
    isLoading: false,
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe("JobWatcherProvider", () => {
  it("indexing + job_id 항목이면 그 job_id 로 구독 시작", () => {
    currentItems = [makeItem({ video_id: "v1", job_id: "job-1" })];
    const captured = mockOpenStreams();
    renderWatcher(makeClient());
    expect(jobStream.streamJobProgress).toHaveBeenCalledTimes(1);
    expect(captured.has("job-1")).toBe(true);
  });

  it("ready 항목·job_id null 항목은 구독 안 함", () => {
    currentItems = [
      makeItem({ video_id: "v1", status: "ready", job_id: null }),
      makeItem({ video_id: "v2", status: "indexing", job_id: null }),
    ];
    mockOpenStreams();
    renderWatcher(makeClient());
    expect(jobStream.streamJobProgress).not.toHaveBeenCalled();
  });

  it("accessToken 없으면 구독 안 함", () => {
    useSessionMock.mockReturnValue({ session: null, user: null, isLoading: false });
    currentItems = [makeItem({})];
    mockOpenStreams();
    renderWatcher(makeClient());
    expect(jobStream.streamJobProgress).not.toHaveBeenCalled();
  });

  it("토큰이 늦게 도착하면 그 시점에 구독 시작", () => {
    useSessionMock.mockReturnValue({ session: null, user: null, isLoading: false });
    currentItems = [makeItem({ video_id: "v1", job_id: "job-1" })];
    const captured = mockOpenStreams();
    const { rerender } = renderWatcher(makeClient());
    expect(jobStream.streamJobProgress).not.toHaveBeenCalled();

    useSessionMock.mockReturnValue({
      session: { access_token: "tok", user: { id: "user-a" } },
      user: { id: "user-a" },
      isLoading: false,
    });
    act(() => rerender());
    expect(captured.has("job-1")).toBe(true);
  });

  it("completed 수신 → 라이브러리+상세 무효화 & justCompletedIds 갱신", () => {
    currentItems = [makeItem({ video_id: "v1", job_id: "job-1" })];
    const captured = mockOpenStreams();
    const client = makeClient();
    const invalidateSpy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderWatcher(client);

    act(() =>
      captured
        .get("job-1")
        ?.handlers.onCompleted({ job_id: "job-1", indexed_at: null }),
    );

    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: LIBRARY_QUERY_KEY });
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: videoDetailQueryKey("v1"),
    });
    expect(result.current.justCompletedIds.has("v1")).toBe(true);
  });

  it("completed + 다른 화면에 있으면 완료 토스트 호출", () => {
    currentPathname = "/"; // 홈
    currentItems = [makeItem({ video_id: "v1", job_id: "job-1" })];
    const captured = mockOpenStreams();
    renderWatcher(makeClient());

    act(() =>
      captured
        .get("job-1")
        ?.handlers.onCompleted({ job_id: "job-1", indexed_at: null }),
    );

    expect(toast.custom).toHaveBeenCalledTimes(1);
  });

  it("completed + 그 영상 상세를 보고 있으면 토스트 생략(무효화는 그대로)", () => {
    currentPathname = "/videos/v1";
    currentItems = [makeItem({ video_id: "v1", job_id: "job-1" })];
    const captured = mockOpenStreams();
    const client = makeClient();
    const invalidateSpy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderWatcher(client);

    act(() =>
      captured
        .get("job-1")
        ?.handlers.onCompleted({ job_id: "job-1", indexed_at: null }),
    );

    expect(toast.custom).not.toHaveBeenCalled();
    // 부수효과는 화면과 무관하게 동작.
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: LIBRARY_QUERY_KEY });
    expect(result.current.justCompletedIds.has("v1")).toBe(true);
  });

  it("완료 토스트 클릭 → 해당 상세로 이동 + 토스트 닫기", () => {
    currentPathname = "/";
    currentItems = [makeItem({ video_id: "v1", job_id: "job-1" })];
    const captured = mockOpenStreams();
    renderWatcher(makeClient());

    act(() =>
      captured
        .get("job-1")
        ?.handlers.onCompleted({ job_id: "job-1", indexed_at: null }),
    );

    // toast.custom 의 (id)=>JSX 렌더 콜백을 그 토스트 id 로 렌더해 보기 버튼 클릭.
    const render0 = (toast.custom as ReturnType<typeof vi.fn>).mock
      .calls[0][0] as (id: string) => ReactNode;
    const { getByRole } = render(<>{render0("toast-id")}</>);
    fireEvent.click(getByRole("button", { name: /노트가 준비됐어요/ }));

    expect(pushMock).toHaveBeenCalledWith("/videos/v1");
    expect(toast.dismiss).toHaveBeenCalledWith("toast-id");
  });

  it("완료 토스트 X(닫기) 클릭 → 닫기만, 이동 없음", () => {
    currentPathname = "/";
    currentItems = [makeItem({ video_id: "v1", job_id: "job-1" })];
    const captured = mockOpenStreams();
    renderWatcher(makeClient());

    act(() =>
      captured
        .get("job-1")
        ?.handlers.onCompleted({ job_id: "job-1", indexed_at: null }),
    );

    const render0 = (toast.custom as ReturnType<typeof vi.fn>).mock
      .calls[0][0] as (id: string) => ReactNode;
    const { getByRole } = render(<>{render0("toast-id")}</>);
    fireEvent.click(getByRole("button", { name: "닫기" }));

    expect(toast.dismiss).toHaveBeenCalledWith("toast-id");
    expect(pushMock).not.toHaveBeenCalled();
  });

  it("실패(error) 수신 시엔 토스트 없음", () => {
    currentPathname = "/";
    currentItems = [makeItem({ video_id: "v1", job_id: "job-1" })];
    const captured = mockOpenStreams();
    renderWatcher(makeClient());

    act(() =>
      captured.get("job-1")?.handlers.onError({
        error_code: "no_transcript",
        message: "RAW",
        retryable: false,
      }),
    );

    expect(toast.custom).not.toHaveBeenCalled();
  });

  it("완료 후 목록이 stale(여전히 indexing) 이어도 같은 job 재구독 안 함", () => {
    currentItems = [makeItem({ video_id: "v1", job_id: "job-1" })];
    const captured = mockOpenStreams();
    const { rerender } = renderWatcher(makeClient());

    act(() =>
      captured
        .get("job-1")
        ?.handlers.onCompleted({ job_id: "job-1", indexed_at: null }),
    );
    // 목록은 아직 indexing 인 채(refetch 전). reconcile 을 한 번 더 돌려도 재구독 없어야.
    act(() => rerender());
    expect(jobStream.streamJobProgress).toHaveBeenCalledTimes(1);
  });

  it("error 수신 → 무효화하되 justCompletedIds 는 그대로(토스트/배지 없음)", () => {
    currentItems = [makeItem({ video_id: "v1", job_id: "job-1" })];
    const captured = mockOpenStreams();
    const client = makeClient();
    const invalidateSpy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderWatcher(client);

    act(() =>
      captured.get("job-1")?.handlers.onError({
        error_code: "no_transcript",
        message: "RAW",
        retryable: false,
      }),
    );

    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: LIBRARY_QUERY_KEY });
    expect(result.current.justCompletedIds.size).toBe(0);
  });

  it("항목이 더 이상 indexing 이 아니면 그 구독 abort", () => {
    currentItems = [makeItem({ video_id: "v1", job_id: "job-1" })];
    const captured = mockOpenStreams();
    const { rerender } = renderWatcher(makeClient());
    const signal = captured.get("job-1")?.signal;
    expect(signal?.aborted).toBe(false);

    currentItems = [makeItem({ video_id: "v1", status: "ready", job_id: null })];
    act(() => rerender());
    expect(signal?.aborted).toBe(true);
  });

  it("연결 끊김(터미널·abort 아닌 종료) → 라이브러리만 무효화, 완료 기록 없음", async () => {
    currentItems = [makeItem({ video_id: "v1", job_id: "job-1" })];
    vi.spyOn(jobStream, "streamJobProgress").mockResolvedValue(undefined);
    const client = makeClient();
    const invalidateSpy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderWatcher(client);

    await waitFor(() =>
      expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: LIBRARY_QUERY_KEY }),
    );
    expect(result.current.justCompletedIds.size).toBe(0);
  });

  it("열린 구독의 job_id 가 바뀌면(재인덱싱 진행) 옛 구독 abort + 새 job 구독", () => {
    currentItems = [makeItem({ video_id: "v1", job_id: "job-1" })];
    const captured = mockOpenStreams();
    const { rerender } = renderWatcher(makeClient());
    const oldSignal = captured.get("job-1")?.signal;

    currentItems = [
      makeItem({ video_id: "v1", status: "indexing", job_id: "job-2" }),
    ];
    act(() => rerender());

    expect(oldSignal?.aborted).toBe(true);
    expect(captured.has("job-2")).toBe(true);
  });

  it("로그아웃(토큰 소실) → 열린 구독 abort + justCompletedIds 비움", () => {
    currentItems = [
      makeItem({ video_id: "v1", job_id: "job-1" }),
      makeItem({ video_id: "v2", job_id: "job-2" }),
    ];
    const captured = mockOpenStreams();
    const { result, rerender } = renderWatcher(makeClient());
    // v1 완료 → justCompletedIds 채움. v2 는 계속 열린 채.
    act(() =>
      captured
        .get("job-1")
        ?.handlers.onCompleted({ job_id: "job-1", indexed_at: null }),
    );
    expect(result.current.justCompletedIds.has("v1")).toBe(true);
    const v2Signal = captured.get("job-2")?.signal;

    useSessionMock.mockReturnValue({ session: null, user: null, isLoading: false });
    act(() => rerender());

    expect(v2Signal?.aborted).toBe(true);
    expect(result.current.justCompletedIds.size).toBe(0);
  });

  it("언마운트 시 모든 구독 abort", () => {
    currentItems = [makeItem({ video_id: "v1", job_id: "job-1" })];
    const captured = mockOpenStreams();
    const { unmount } = renderWatcher(makeClient());
    const signal = captured.get("job-1")?.signal;
    expect(signal?.aborted).toBe(false);
    unmount();
    expect(signal?.aborted).toBe(true);
  });

  it("Provider 밖에서 useJobWatcher 호출 시 throw", () => {
    expect(() => renderHook(() => useJobWatcher())).toThrow(/JobWatcherProvider/);
  });
});

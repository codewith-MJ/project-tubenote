import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/errors";
import * as videosApi from "@/lib/api/videos";
import { useLibrary } from "@/lib/hooks/use-library";

const useSessionMock = vi.fn();
vi.mock("@/lib/hooks/use-session", () => ({
  useSession: () => useSessionMock(),
}));

// 각 테스트가 빈 캐시에서 시작하도록 QueryClient를 새로 만들고,
// 테스트에서는 재시도를 꺼 실패를 즉시 error로 노출시킨다.
function createWrapper() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  }
  return Wrapper;
}

const sample: videosApi.LibraryItem[] = [
  {
    video_id: "abc",
    title: "샘플",
    indexed_at: null,
    added_at: "2026-06-05",
    status: "indexing",
    job_id: null,
  },
];

beforeEach(() => {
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

describe("useLibrary", () => {
  it("세션 로딩 중이면 isLoading=true, 요청 안 함", () => {
    useSessionMock.mockReturnValue({
      session: null,
      user: null,
      isLoading: true,
    });
    const spy = vi.spyOn(videosApi, "listLibrary").mockResolvedValue(sample);
    const { result } = renderHook(() => useLibrary(), {
      wrapper: createWrapper(),
    });
    expect(result.current.isLoading).toBe(true);
    expect(spy).not.toHaveBeenCalled();
  });

  it("정상 fetch → items 세팅", async () => {
    vi.spyOn(videosApi, "listLibrary").mockResolvedValue(sample);
    const { result } = renderHook(() => useLibrary(), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.items).toEqual(sample);
    expect(result.current.error).toBeNull();
  });

  it("에러 → ApiError 보존, items 빈 배열", async () => {
    const err = new ApiError(500, "server_error", "boom", false, "");
    vi.spyOn(videosApi, "listLibrary").mockRejectedValue(err);
    const { result } = renderHook(() => useLibrary(), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.error).toBe(err);
    expect(result.current.items).toEqual([]);
  });

  it("refetch 호출 시 재요청", async () => {
    const spy = vi.spyOn(videosApi, "listLibrary").mockResolvedValue(sample);
    const { result } = renderHook(() => useLibrary(), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(spy).toHaveBeenCalledTimes(1);
    await act(async () => {
      await result.current.refetch();
    });
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it("계정 전환(userId 변경) 시 새 키로 다시 fetch", async () => {
    const other: videosApi.LibraryItem[] = [
      {
        video_id: "xyz",
        title: "다른계정",
        indexed_at: null,
        added_at: "2026-06-06",
        status: "indexing",
        job_id: null,
      },
    ];
    const spy = vi
      .spyOn(videosApi, "listLibrary")
      .mockResolvedValueOnce(sample)
      .mockResolvedValueOnce(other);

    const { result, rerender } = renderHook(() => useLibrary(), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.items).toEqual(sample));

    // 다른 계정으로 전환 → 키가 ["library","user-b"]로 바뀌어 새로 fetch.
    useSessionMock.mockReturnValue({
      session: { access_token: "tok-b", user: { id: "user-b" } },
      user: { id: "user-b" },
      isLoading: false,
    });
    rerender();

    await waitFor(() => expect(result.current.items).toEqual(other));
    expect(spy).toHaveBeenCalledTimes(2);
  });
});

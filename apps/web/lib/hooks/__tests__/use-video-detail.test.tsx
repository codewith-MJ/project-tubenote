import {
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/errors";
import * as videosApi from "@/lib/api/videos";
import { useVideoDetail } from "@/lib/hooks/use-video-detail";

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

const sample: videosApi.VideoDetail = {
  video_id: "abc",
  title: "샘플",
  duration_sec: 120,
  indexed_at: null,
  chapters: [],
  job: null,
};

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

describe("useVideoDetail", () => {
  it("세션 로딩 중이면 isLoading=true", () => {
    useSessionMock.mockReturnValue({
      session: null,
      user: null,
      isLoading: true,
    });
    const spy = vi.spyOn(videosApi, "getVideoDetail").mockResolvedValue(sample);
    const { result } = renderHook(() => useVideoDetail("abc"), {
      wrapper: createWrapper(),
    });
    expect(result.current.isLoading).toBe(true);
    expect(spy).not.toHaveBeenCalled();
  });

  it("정상 fetch → video 세팅", async () => {
    vi.spyOn(videosApi, "getVideoDetail").mockResolvedValue(sample);
    const { result } = renderHook(() => useVideoDetail("abc"), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.video).toEqual(sample);
    expect(result.current.error).toBeNull();
  });

  it("404 → ApiError 보존", async () => {
    const err = new ApiError(404, "video_not_found", "not found", false, "");
    vi.spyOn(videosApi, "getVideoDetail").mockRejectedValue(err);
    const { result } = renderHook(() => useVideoDetail("abc"), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.error).toBe(err);
    expect(result.current.video).toBeNull();
  });

  it("refetch 호출 시 재요청", async () => {
    const spy = vi.spyOn(videosApi, "getVideoDetail").mockResolvedValue(sample);
    const { result } = renderHook(() => useVideoDetail("abc"), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(spy).toHaveBeenCalledTimes(1);
    await act(async () => {
      await result.current.refetch();
    });
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it("videoId 변경 시 refetch", async () => {
    const spy = vi
      .spyOn(videosApi, "getVideoDetail")
      .mockImplementation(async (_t, id) => ({ ...sample, video_id: id }));
    const { result, rerender } = renderHook(({ id }) => useVideoDetail(id), {
      initialProps: { id: "abc" },
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.video?.video_id).toBe("abc"));
    rerender({ id: "xyz" });
    await waitFor(() => expect(result.current.video?.video_id).toBe("xyz"));
    expect(spy).toHaveBeenCalledTimes(2);
  });
});

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/errors";
import * as videosApi from "@/lib/api/videos";
import { askHistoryQueryKey } from "@/lib/hooks/use-ask-history";
import { LIBRARY_QUERY_KEY } from "@/lib/hooks/use-library";
import { useRemoveFromLibrary } from "@/lib/hooks/use-remove-from-library";

const useSessionMock = vi.fn();
vi.mock("@/lib/hooks/use-session", () => ({
  useSession: () => useSessionMock(),
}));

const toastSuccessMock = vi.fn();
const toastErrorMock = vi.fn();
vi.mock("sonner", () => ({
  toast: {
    success: (...args: unknown[]) => toastSuccessMock(...args),
    error: (...args: unknown[]) => toastErrorMock(...args),
  },
}));

const routerPushMock = vi.fn();
let mockPathname = "/";
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: routerPushMock }),
  usePathname: () => mockPathname,
}));

const USER_ID = "user-a";
const KEY = [...LIBRARY_QUERY_KEY, USER_ID];

function makeItem(
  overrides: Partial<videosApi.LibraryItem> = {},
): videosApi.LibraryItem {
  return {
    video_id: "v1",
    title: "샘플",
    indexed_at: null,
    added_at: "2026-06-05",
    status: "indexing",
    job_id: null,
    ...overrides,
  };
}

// QueryClient를 테스트가 직접 잡고 캐시를 seed/검증한다.
function setup() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  }
  const { result } = renderHook(() => useRemoveFromLibrary(), {
    wrapper: Wrapper,
  });
  return { client, result };
}

beforeEach(() => {
  mockPathname = "/";
  useSessionMock.mockReturnValue({
    session: { access_token: "tok", user: { id: USER_ID } },
    user: { id: USER_ID },
    isLoading: false,
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe("useRemoveFromLibrary", () => {
  it("낙관적 제거: 정확한 사용자 스코프 키에서 해당 항목만 즉시 제거", async () => {
    const item1 = makeItem({ video_id: "v1" });
    const item2 = makeItem({ video_id: "v2", title: "다른 것" });

    // fetch 응답을 보류시켜, resolve 전에 캐시가 이미 줄었는지(낙관적) 확인.
    let resolveDelete: () => void = () => {};
    vi.spyOn(videosApi, "removeFromLibrary").mockReturnValue(
      new Promise<void>((resolve) => {
        resolveDelete = resolve;
      }),
    );

    const { client, result } = setup();
    client.setQueryData(KEY, [item1, item2]);

    act(() => {
      result.current.mutate("v1");
    });

    // resolve 전: 이미 v1이 빠져 있어야 함(낙관적).
    await waitFor(() =>
      expect(client.getQueryData(KEY)).toEqual([item2]),
    );

    act(() => {
      resolveDelete();
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(client.getQueryData(KEY)).toEqual([item2]);
    expect(videosApi.removeFromLibrary).toHaveBeenCalledWith("tok", "v1");
  });

  it("실패 시 롤백 + 실패 토스트", async () => {
    const item1 = makeItem({ video_id: "v1" });
    const item2 = makeItem({ video_id: "v2" });
    vi.spyOn(videosApi, "removeFromLibrary").mockRejectedValue(
      new ApiError(500, "server_error", "boom", false, ""),
    );

    const { client, result } = setup();
    client.setQueryData(KEY, [item1, item2]);

    act(() => {
      result.current.mutate("v1");
    });
    await waitFor(() => expect(result.current.isError).toBe(true));

    // 롤백: 원래 두 항목으로 복원.
    expect(client.getQueryData(KEY)).toEqual([item1, item2]);
    expect(toastErrorMock).toHaveBeenCalledTimes(1);
    expect(toastSuccessMock).not.toHaveBeenCalled();
    expect(routerPushMock).not.toHaveBeenCalled();
  });

  it("성공 시 성공 토스트 + prefix invalidate", async () => {
    vi.spyOn(videosApi, "removeFromLibrary").mockResolvedValue(undefined);
    const { client, result } = setup();
    const invalidateSpy = vi.spyOn(client, "invalidateQueries");
    client.setQueryData(KEY, [makeItem({ video_id: "v1" })]);

    act(() => {
      result.current.mutate("v1");
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(toastSuccessMock).toHaveBeenCalledTimes(1);
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: LIBRARY_QUERY_KEY,
    });
  });

  it("성공 시 해당 영상의 ask-history 캐시를 폐기", async () => {
    // BE 가 영상 제거 시 ask_history 를 동반 삭제하므로, FE 캐시에 stale Q&A 가 남으면 안 된다.
    vi.spyOn(videosApi, "removeFromLibrary").mockResolvedValue(undefined);
    const { client, result } = setup();
    const askKey = askHistoryQueryKey(USER_ID, "v1");
    client.setQueryData(askKey, { pages: [], pageParams: [] });

    act(() => {
      result.current.mutate("v1");
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(client.getQueryData(askKey)).toBeUndefined();
  });

  it("실패 시 ask-history 캐시는 보존(BE 가 안 지웠으므로)", async () => {
    vi.spyOn(videosApi, "removeFromLibrary").mockRejectedValue(
      new ApiError(500, "server_error", "boom", false, ""),
    );
    const { client, result } = setup();
    const askKey = askHistoryQueryKey(USER_ID, "v1");
    const seeded = { pages: [], pageParams: [] };
    client.setQueryData(askKey, seeded);

    act(() => {
      result.current.mutate("v1");
    });
    await waitFor(() => expect(result.current.isError).toBe(true));

    expect(client.getQueryData(askKey)).toEqual(seeded);
  });

  it("보던 영상을 제거하면 홈으로 이동", async () => {
    mockPathname = "/videos/v1";
    vi.spyOn(videosApi, "removeFromLibrary").mockResolvedValue(undefined);
    const { result } = setup();

    act(() => {
      result.current.mutate("v1");
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(routerPushMock).toHaveBeenCalledWith("/");
  });

  it("다른 화면에서 제거하면 이동하지 않음", async () => {
    mockPathname = "/videos/other";
    vi.spyOn(videosApi, "removeFromLibrary").mockResolvedValue(undefined);
    const { result } = setup();

    act(() => {
      result.current.mutate("v1");
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(routerPushMock).not.toHaveBeenCalled();
  });
});

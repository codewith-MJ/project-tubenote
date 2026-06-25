import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/errors";
import * as videosApi from "@/lib/api/videos";
import { useAskHistory } from "@/lib/hooks/use-ask-history";

const useSessionMock = vi.fn();
vi.mock("@/lib/hooks/use-session", () => ({
  useSession: () => useSessionMock(),
}));

function createWrapper() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  }
  return Wrapper;
}

function makeItem(ask_id: string): videosApi.AskHistoryItem {
  return {
    ask_id,
    query: `q-${ask_id}`,
    answer: `a-${ask_id}`,
    citations: [],
    route: "factual",
    latency_ms: 100,
    error_code: null,
    created_at: "2026-06-18T00:00:00Z",
  };
}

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

describe("useAskHistory", () => {
  it("세션 로딩 중이면 isLoading=true, 요청 안 함", () => {
    useSessionMock.mockReturnValue({ session: null, user: null, isLoading: true });
    const spy = vi
      .spyOn(videosApi, "listAskHistory")
      .mockResolvedValue({ items: [], next_cursor: null });

    const { result } = renderHook(() => useAskHistory("v1"), {
      wrapper: createWrapper(),
    });
    expect(result.current.isLoading).toBe(true);
    expect(spy).not.toHaveBeenCalled();
  });

  it("성공 단일 페이지 → 항목 노출, hasNextPage=false", async () => {
    vi.spyOn(videosApi, "listAskHistory").mockResolvedValue({
      items: [makeItem("a2"), makeItem("a1")],
      next_cursor: null,
    });

    const { result } = renderHook(() => useAskHistory("v1"), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.items).toHaveLength(2);
    expect(result.current.hasNextPage).toBe(false);
    expect(result.current.error).toBeNull();
  });

  it("빈 기록 → 빈 배열", async () => {
    vi.spyOn(videosApi, "listAskHistory").mockResolvedValue({
      items: [],
      next_cursor: null,
    });
    const { result } = renderHook(() => useAskHistory("v1"), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.items).toEqual([]);
  });

  it("ApiError 보존, items 빈 배열", async () => {
    const err = new ApiError(500, "server_error", "boom", false, "");
    vi.spyOn(videosApi, "listAskHistory").mockRejectedValue(err);
    const { result } = renderHook(() => useAskHistory("v1"), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.error).toBe(err);
    expect(result.current.items).toEqual([]);
  });

  it("newest-first 페이지들을 oldest-first 로 평탄화 — page1=[C,B]·page2=[A] → [A,B,C]", async () => {
    // BE 는 최신→과거로 페이징한다. 첫 페이지가 최신([C,B]), 다음 커서로 과거([A]).
    const spy = vi
      .spyOn(videosApi, "listAskHistory")
      .mockResolvedValueOnce({
        items: [makeItem("C"), makeItem("B")],
        next_cursor: "cur1",
      })
      .mockResolvedValueOnce({ items: [makeItem("A")], next_cursor: null });

    const { result } = renderHook(() => useAskHistory("v1"), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.hasNextPage).toBe(true));

    await act(async () => {
      await result.current.fetchNextPage();
    });
    await waitFor(() => expect(result.current.items).toHaveLength(3));

    expect(result.current.items.map((i) => i.ask_id)).toEqual(["A", "B", "C"]);
    expect(result.current.hasNextPage).toBe(false);
    // 두 번째 요청은 첫 페이지의 next_cursor 를 그대로 echo.
    expect(spy).toHaveBeenLastCalledWith("tok", "v1", {
      limit: 20,
      cursor: "cur1",
    });
  });

  it("next_cursor 가 있으면 hasNextPage=true", async () => {
    vi.spyOn(videosApi, "listAskHistory").mockResolvedValue({
      items: [makeItem("a1")],
      next_cursor: "more",
    });
    const { result } = renderHook(() => useAskHistory("v1"), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.hasNextPage).toBe(true);
  });

  it("계정 전환(userId 변경) 시 새 키로 다시 fetch", async () => {
    const spy = vi
      .spyOn(videosApi, "listAskHistory")
      .mockResolvedValueOnce({ items: [makeItem("a1")], next_cursor: null })
      .mockResolvedValueOnce({ items: [makeItem("b1")], next_cursor: null });

    const { result, rerender } = renderHook(() => useAskHistory("v1"), {
      wrapper: createWrapper(),
    });
    await waitFor(() =>
      expect(result.current.items.map((i) => i.ask_id)).toEqual(["a1"]),
    );

    useSessionMock.mockReturnValue({
      session: { access_token: "tok-b", user: { id: "user-b" } },
      user: { id: "user-b" },
      isLoading: false,
    });
    rerender();

    await waitFor(() =>
      expect(result.current.items.map((i) => i.ask_id)).toEqual(["b1"]),
    );
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it("평탄화는 캐시 페이지를 변형하지 않는다(원본 newest-first 보존)", async () => {
    const page = { items: [makeItem("C"), makeItem("B")], next_cursor: null };
    vi.spyOn(videosApi, "listAskHistory").mockResolvedValue(page);
    const { result } = renderHook(() => useAskHistory("v1"), {
      wrapper: createWrapper(),
    });
    await waitFor(() => expect(result.current.items).toHaveLength(2));
    // 노출은 oldest-first([B,C]) 지만 원본 page.items 는 그대로 [C,B].
    expect(result.current.items.map((i) => i.ask_id)).toEqual(["B", "C"]);
    expect(page.items.map((i) => i.ask_id)).toEqual(["C", "B"]);
  });
});

import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as askStream from "@/lib/api/ask-stream";
import type { AskStreamHandlers } from "@/lib/api/ask-stream";
import { ApiError } from "@/lib/api/errors";
import { useAsk, type AskMessage } from "@/lib/hooks/use-ask";

const useSessionMock = vi.fn();
vi.mock("@/lib/hooks/use-session", () => ({
  useSession: () => useSessionMock(),
}));

type Captured = {
  token: string;
  params: askStream.AskParams;
  handlers: AskStreamHandlers;
  signal?: AbortSignal;
};

// streamAsk 를 "열린 스트림"으로 모킹: 호출 인자를 잡아두고, resolve 시점을
// 테스트가 직접 제어할 수 있는 promise 를 돌려준다(델타→done/error 후 종료 흉내).
function mockStream(): {
  ref: { current: Captured | null };
  resolveStream: () => void;
} {
  const ref: { current: Captured | null } = { current: null };
  let resolve: (() => void) | null = null;
  vi.spyOn(askStream, "streamAsk").mockImplementation(
    async (token, params, handlers, signal) => {
      ref.current = { token, params, handlers, signal };
      return new Promise<void>((r) => {
        resolve = r;
      });
    },
  );
  return { ref, resolveStream: () => resolve?.() };
}

function assistantAt(messages: AskMessage[], idx: number) {
  const m = messages[idx];
  if (m === undefined || m.role !== "assistant") {
    throw new Error(`messages[${idx}] 가 assistant 가 아님`);
  }
  return m;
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

describe("useAsk", () => {
  it("ask → user + 빈 assistant 추가, isStreaming true, streamAsk 1회 호출", () => {
    const { ref } = mockStream();
    const { result } = renderHook(() => useAsk("vid-1"));

    act(() => result.current.ask("이 영상 핵심이 뭐야?"));

    expect(result.current.messages).toHaveLength(2);
    expect(result.current.messages[0]).toMatchObject({
      role: "user",
      content: "이 영상 핵심이 뭐야?",
    });
    expect(assistantAt(result.current.messages, 1)).toMatchObject({
      role: "assistant",
      content: "",
      status: "streaming",
    });
    expect(result.current.isStreaming).toBe(true);
    expect(askStream.streamAsk).toHaveBeenCalledTimes(1);
    expect(ref.current?.token).toBe("tok");
    expect(ref.current?.params).toEqual({
      videoId: "vid-1",
      query: "이 영상 핵심이 뭐야?",
    });
  });

  it("onDelta → 마지막 assistant content 순서 누적", () => {
    const { ref } = mockStream();
    const { result } = renderHook(() => useAsk("vid-1"));

    act(() => result.current.ask("q"));
    act(() => ref.current?.handlers.onDelta("이 "));
    act(() => ref.current?.handlers.onDelta("영상은 "));
    act(() => ref.current?.handlers.onDelta("요약입니다"));

    expect(assistantAt(result.current.messages, 1).content).toBe(
      "이 영상은 요약입니다",
    );
  });

  it("onDone → citations·status done, isStreaming false", async () => {
    const { ref, resolveStream } = mockStream();
    const { result } = renderHook(() => useAsk("vid-1"));
    const citations = [{ chunk_id: "c1", quote: "발췌", anchor_sec: 42 }];

    act(() => result.current.ask("q"));
    act(() => ref.current?.handlers.onDelta("요약"));
    act(() =>
      ref.current?.handlers.onDone({
        route: "factual",
        citations,
        latency_ms: 1234,
      }),
    );
    await act(async () => resolveStream());

    const a = assistantAt(result.current.messages, 1);
    expect(a.content).toBe("요약");
    expect(a.citations).toEqual(citations);
    expect(a.status).toBe("done");
    expect(result.current.isStreaming).toBe(false);
  });

  it("델타 후 onError → 흘린 본문 폐기, errorCode 저장·status error", async () => {
    const { ref, resolveStream } = mockStream();
    const { result } = renderHook(() => useAsk("vid-1"));

    act(() => result.current.ask("q"));
    act(() => ref.current?.handlers.onDelta("근거 없는 답 일부"));
    act(() =>
      ref.current?.handlers.onError({
        error_code: "no_grounding",
        message: "근거 없음",
        retryable: false,
      }),
    );
    await act(async () => resolveStream());

    const a = assistantAt(result.current.messages, 1);
    expect(a.content).toBe("");
    expect(a.citations).toEqual([]);
    expect(a.errorCode).toBe("no_grounding");
    expect(a.status).toBe("error");
    expect(result.current.isStreaming).toBe(false);
  });

  it("스트리밍 중 재질문 → 잠금(두 번째 ask 무시)", () => {
    mockStream();
    const { result } = renderHook(() => useAsk("vid-1"));

    act(() => result.current.ask("q1"));
    act(() => result.current.ask("q2"));

    expect(askStream.streamAsk).toHaveBeenCalledTimes(1);
    expect(result.current.messages).toHaveLength(2);
  });

  it("비-200(ApiError reject) → errorCode 저장·status error·본문 없음", async () => {
    vi.spyOn(askStream, "streamAsk").mockRejectedValue(
      new ApiError(409, "indexing_incomplete", "아직 처리 중", true, ""),
    );
    const { result } = renderHook(() => useAsk("vid-1"));

    act(() => result.current.ask("q"));
    await waitFor(() => expect(result.current.isStreaming).toBe(false));

    const a = assistantAt(result.current.messages, 1);
    expect(a.errorCode).toBe("indexing_incomplete");
    expect(a.status).toBe("error");
    expect(a.content).toBe("");
  });

  it("공백/빈 query → 무시(메시지·streamAsk 0)", () => {
    mockStream();
    const { result } = renderHook(() => useAsk("vid-1"));

    act(() => result.current.ask("   "));

    expect(result.current.messages).toHaveLength(0);
    expect(askStream.streamAsk).not.toHaveBeenCalled();
  });

  it("언마운트 → 진행 중 스트림 abort", () => {
    const { ref } = mockStream();
    const { result, unmount } = renderHook(() => useAsk("vid-1"));

    act(() => result.current.ask("q"));
    expect(ref.current?.signal?.aborted).toBe(false);
    unmount();
    expect(ref.current?.signal?.aborted).toBe(true);
  });

  it("videoId 변경 → 대화 비우고 이전 스트림 abort", () => {
    const { ref } = mockStream();
    const { result, rerender } = renderHook(({ vid }) => useAsk(vid), {
      initialProps: { vid: "vid-1" },
    });

    act(() => result.current.ask("q"));
    const prevSignal = ref.current?.signal;

    rerender({ vid: "vid-2" });

    expect(result.current.messages).toHaveLength(0);
    expect(result.current.isStreaming).toBe(false);
    expect(prevSignal?.aborted).toBe(true);
  });
});

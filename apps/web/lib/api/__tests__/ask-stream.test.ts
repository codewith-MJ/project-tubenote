import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../errors";
import { streamAsk, type AskStreamHandlers } from "../ask-stream";

const TOKEN = "test-access-token";
const BASE = "http://localhost:8000";
const VIDEO_ID = "vid-1";
const QUERY = "이 영상 핵심이 뭐야?";

function sseResponse(chunks: string[]): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk));
      }
      controller.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { "Content-Type": "text/event-stream" },
  });
}

function recordingHandlers(): AskStreamHandlers & {
  deltas: string[];
  done: unknown[];
  errors: unknown[];
} {
  const deltas: string[] = [];
  const done: unknown[] = [];
  const errors: unknown[] = [];
  return {
    deltas,
    done,
    errors,
    onDelta: (t) => deltas.push(t),
    onDone: (e) => done.push(e),
    onError: (e) => errors.push(e),
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("streamAsk", () => {
  it("단일 delta 프레임 → onDelta 호출, POST·바디·Authorization 전송", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(sseResponse(['event: delta\ndata: {"text":"안녕"}\n\n']));
    const h = recordingHandlers();

    await streamAsk(TOKEN, { videoId: VIDEO_ID, query: QUERY }, h);

    expect(h.deltas).toEqual(["안녕"]);
    const [url, init] = fetchSpy.mock.calls[0];
    expect(url).toBe(`${BASE}/ask`);
    expect(init?.method).toBe("POST");
    expect(new Headers(init?.headers).get("Authorization")).toBe(
      `Bearer ${TOKEN}`,
    );
    expect(new Headers(init?.headers).get("Content-Type")).toBe(
      "application/json",
    );
    expect(JSON.parse(init?.body as string)).toEqual({
      video_id: VIDEO_ID,
      query: QUERY,
    });
  });

  it("여러 delta 프레임 → 순서대로 onDelta 누적", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sseResponse([
        'event: delta\ndata: {"text":"이 "}\n\n',
        'event: delta\ndata: {"text":"영상은 "}\n\n',
        'event: delta\ndata: {"text":"요약입니다"}\n\n',
      ]),
    );
    const h = recordingHandlers();

    await streamAsk(TOKEN, { videoId: VIDEO_ID, query: QUERY }, h);

    expect(h.deltas).toEqual(["이 ", "영상은 ", "요약입니다"]);
  });

  it("프레임이 청크 경계에 걸쳐 와도 버퍼링 후 파싱", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sseResponse(["event: delta\ndata: {", '"text":"쪼개진 텍스트"', "}\n\n"]),
    );
    const h = recordingHandlers();

    await streamAsk(TOKEN, { videoId: VIDEO_ID, query: QUERY }, h);

    expect(h.deltas).toEqual(["쪼개진 텍스트"]);
  });

  it(": keepalive 주석 라인은 무시", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sseResponse([": keepalive\n\n", 'event: delta\ndata: {"text":"답변"}\n\n']),
    );
    const h = recordingHandlers();

    await streamAsk(TOKEN, { videoId: VIDEO_ID, query: QUERY }, h);

    expect(h.deltas).toEqual(["답변"]);
  });

  it("done 이벤트 → onDone 호출 (route·citations·latency_ms)", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sseResponse([
        'event: delta\ndata: {"text":"요약"}\n\n',
        'event: done\ndata: {"route":"factual","citations":[{"chunk_id":"c1","quote":"발췌","anchor_sec":42}],"latency_ms":1234}\n\n',
      ]),
    );
    const h = recordingHandlers();

    await streamAsk(TOKEN, { videoId: VIDEO_ID, query: QUERY }, h);

    expect(h.deltas).toEqual(["요약"]);
    expect(h.done).toEqual([
      {
        route: "factual",
        citations: [{ chunk_id: "c1", quote: "발췌", anchor_sec: 42 }],
        latency_ms: 1234,
      },
    ]);
  });

  it("error 이벤트 → onError 호출", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sseResponse([
        'event: error\ndata: {"error_code":"no_grounding","message":"근거 없음","retryable":false}\n\n',
      ]),
    );
    const h = recordingHandlers();

    await streamAsk(TOKEN, { videoId: VIDEO_ID, query: QUERY }, h);

    expect(h.errors).toEqual([
      { error_code: "no_grounding", message: "근거 없음", retryable: false },
    ]);
  });

  it("abort 시 중단 — 이후 프레임 콜백 안 됨", async () => {
    const controller = new AbortController();
    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(encoder.encode('event: delta\ndata: {"text":"첫 토큰"}\n\n'));
        controller.abort();
        c.enqueue(encoder.encode('event: delta\ndata: {"text":"중단 후"}\n\n'));
        c.close();
      },
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(stream, { status: 200 }),
    );
    const h = recordingHandlers();

    await streamAsk(
      TOKEN,
      { videoId: VIDEO_ID, query: QUERY },
      h,
      controller.signal,
    );

    expect(h.deltas).toEqual(["첫 토큰"]);
  });

  it("비-200 → status 보존해 ApiError throw", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: {
            error_code: "indexing_incomplete",
            message: "아직 처리 중",
            retryable: true,
          },
        }),
        { status: 409, headers: { "Content-Type": "application/json" } },
      ),
    );
    const h = recordingHandlers();

    const promise = streamAsk(TOKEN, { videoId: VIDEO_ID, query: QUERY }, h);
    await expect(promise).rejects.toBeInstanceOf(ApiError);
    await expect(promise).rejects.toMatchObject({
      status: 409,
      errorCode: "indexing_incomplete",
    });
    expect(h.deltas).toHaveLength(0);
  });
});

import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../errors";
import { streamJobProgress, type JobStreamHandlers } from "../job-stream";

const TOKEN = "test-access-token";
const BASE = "http://localhost:8000";
const JOB_ID = "job-1";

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

function recordingHandlers(): JobStreamHandlers & {
  stages: unknown[];
  completed: unknown[];
  errors: unknown[];
} {
  const stages: unknown[] = [];
  const completed: unknown[] = [];
  const errors: unknown[] = [];
  return {
    stages,
    completed,
    errors,
    onStage: (e) => stages.push(e),
    onCompleted: (e) => completed.push(e),
    onError: (e) => errors.push(e),
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("streamJobProgress", () => {
  it("단일 stage_started 프레임 → onStage 호출, Authorization 헤더 전송", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sseResponse([
        'event: stage_started\ndata: {"stage":"transcript_fetch","stage_index":1,"total_stages":3}\n\n',
      ]),
    );
    const h = recordingHandlers();

    await streamJobProgress(TOKEN, JOB_ID, h);

    expect(h.stages).toEqual([
      { stage: "transcript_fetch", stage_index: 1, total_stages: 3 },
    ]);
    const [url, init] = fetchSpy.mock.calls[0];
    expect(url).toBe(`${BASE}/jobs/${JOB_ID}/stream`);
    expect(new Headers(init?.headers).get("Authorization")).toBe(
      `Bearer ${TOKEN}`,
    );
  });

  it("프레임이 청크 경계에 걸쳐 와도 버퍼링 후 파싱", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sseResponse([
        "event: stage_started\ndata: {",
        '"stage":"chunking","stage_index":3,"tot',
        'al_stages":3}\n\n',
      ]),
    );
    const h = recordingHandlers();

    await streamJobProgress(TOKEN, JOB_ID, h);

    expect(h.stages).toEqual([
      { stage: "chunking", stage_index: 3, total_stages: 3 },
    ]);
  });

  it(": keepalive 주석 라인은 무시", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sseResponse([
        ": keepalive\n\n",
        'event: stage_started\ndata: {"stage":"chapter_split","stage_index":2,"total_stages":3}\n\n',
      ]),
    );
    const h = recordingHandlers();

    await streamJobProgress(TOKEN, JOB_ID, h);

    expect(h.stages).toHaveLength(1);
    expect(h.stages[0]).toMatchObject({ stage: "chapter_split" });
  });

  it("completed 이벤트 → onCompleted 호출", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sseResponse([
        'event: completed\ndata: {"job_id":"job-1","indexed_at":null}\n\n',
      ]),
    );
    const h = recordingHandlers();

    await streamJobProgress(TOKEN, JOB_ID, h);

    expect(h.completed).toEqual([{ job_id: "job-1", indexed_at: null }]);
  });

  it("error 이벤트 → onError 호출", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sseResponse([
        'event: error\ndata: {"error_code":"transcript_unavailable","message":"자막 없음","retryable":false}\n\n',
      ]),
    );
    const h = recordingHandlers();

    await streamJobProgress(TOKEN, JOB_ID, h);

    expect(h.errors).toEqual([
      {
        error_code: "transcript_unavailable",
        message: "자막 없음",
        retryable: false,
      },
    ]);
  });

  it("여러 stage 후 completed → 순서대로 콜백", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      sseResponse([
        'event: stage_started\ndata: {"stage":"transcript_fetch","stage_index":1,"total_stages":3}\n\n',
        'event: stage_started\ndata: {"stage":"chapter_split","stage_index":2,"total_stages":3}\n\n',
        'event: completed\ndata: {"job_id":"job-1","indexed_at":null}\n\n',
      ]),
    );
    const h = recordingHandlers();

    await streamJobProgress(TOKEN, JOB_ID, h);

    expect(h.stages).toHaveLength(2);
    expect(h.completed).toHaveLength(1);
  });

  it("abort 시 중단 — 이후 프레임 콜백 안 됨", async () => {
    const controller = new AbortController();
    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(
          encoder.encode(
            'event: stage_started\ndata: {"stage":"transcript_fetch","stage_index":1,"total_stages":3}\n\n',
          ),
        );
        controller.abort();
        c.enqueue(
          encoder.encode(
            'event: stage_started\ndata: {"stage":"chunking","stage_index":3,"total_stages":3}\n\n',
          ),
        );
        c.close();
      },
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(stream, { status: 200 }),
    );
    const h = recordingHandlers();

    await streamJobProgress(TOKEN, JOB_ID, h, controller.signal);

    expect(h.stages).toEqual([
      { stage: "transcript_fetch", stage_index: 1, total_stages: 3 },
    ]);
  });

  it("비-200 → status 보존해 ApiError throw", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: {
            error_code: "job_not_found",
            message: "없음",
            retryable: false,
          },
        }),
        { status: 404, headers: { "Content-Type": "application/json" } },
      ),
    );
    const h = recordingHandlers();

    const promise = streamJobProgress(TOKEN, JOB_ID, h);
    await expect(promise).rejects.toBeInstanceOf(ApiError);
    await expect(promise).rejects.toMatchObject({
      status: 404,
      errorCode: "job_not_found",
    });
    expect(h.stages).toHaveLength(0);
  });
});

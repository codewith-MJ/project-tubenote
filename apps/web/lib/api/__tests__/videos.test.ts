import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../errors";
import {
  getVideoDetail,
  listLibrary,
  registerVideo,
  removeFromLibrary,
  type LibraryItem,
  type RegisterVideoResponse,
  type VideoDetail,
} from "../videos";

const TOKEN = "test-access-token";
const BASE = "http://localhost:8000";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function errorEnvelope(
  status: number,
  errorCode: string,
  message = "err",
  retryable = false,
): Response {
  return jsonResponse(status, { error_code: errorCode, message, retryable });
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("registerVideo", () => {
  it("201 → status 201 + body 반환, Authorization·Content-Type 헤더 전송", async () => {
    const body: RegisterVideoResponse = {
      video_id: "v1",
      job_id: "j1",
      already_indexed: false,
      already_indexing: false,
      newly_added: true,
    };
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse(201, body));

    const result = await registerVideo(TOKEN, "https://youtu.be/abc");

    expect(result).toEqual({ status: 201, body });
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const [url, init] = fetchSpy.mock.calls[0];
    expect(url).toBe(`${BASE}/videos`);
    expect(init?.method).toBe("POST");
    const headers = new Headers(init?.headers);
    expect(headers.get("Authorization")).toBe(`Bearer ${TOKEN}`);
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(init?.body).toBe(JSON.stringify({ url: "https://youtu.be/abc" }));
  });

  it("202 → status 202, already_indexing true", async () => {
    const body: RegisterVideoResponse = {
      video_id: "v1",
      job_id: "j1",
      already_indexed: false,
      already_indexing: true,
      newly_added: false,
    };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse(202, body));

    const result = await registerVideo(TOKEN, "https://youtu.be/abc");

    expect(result.status).toBe(202);
    expect(result.body.already_indexing).toBe(true);
  });

  it("200 → status 200, job_id null, already_indexed true", async () => {
    const body: RegisterVideoResponse = {
      video_id: "v1",
      job_id: null,
      already_indexed: true,
      already_indexing: false,
      newly_added: false,
    };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse(200, body));

    const result = await registerVideo(TOKEN, "https://youtu.be/abc");

    expect(result.status).toBe(200);
    expect(result.body.job_id).toBeNull();
    expect(result.body.already_indexed).toBe(true);
  });

  it("400 invalid_url → ApiError throw", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      errorEnvelope(400, "invalid_url"),
    );

    await expect(registerVideo(TOKEN, "not-a-url")).rejects.toMatchObject({
      status: 400,
      errorCode: "invalid_url",
    });
  });

  it("422 video_too_long → ApiError throw", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      errorEnvelope(422, "video_too_long"),
    );

    const promise = registerVideo(TOKEN, "https://youtu.be/abc");
    await expect(promise).rejects.toBeInstanceOf(ApiError);
    await expect(promise).rejects.toMatchObject({
      status: 422,
      errorCode: "video_too_long",
    });
  });

  it("422 metadata_unavailable → ApiError throw", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      errorEnvelope(422, "metadata_unavailable"),
    );

    await expect(
      registerVideo(TOKEN, "https://youtu.be/abc"),
    ).rejects.toMatchObject({
      status: 422,
      errorCode: "metadata_unavailable",
    });
  });

  it("401 → ApiError throw (errorCode auth_required)", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      errorEnvelope(401, "auth_required"),
    );

    await expect(
      registerVideo(TOKEN, "https://youtu.be/abc"),
    ).rejects.toMatchObject({ status: 401, errorCode: "auth_required" });
  });
});

describe("listLibrary", () => {
  it("200 → 배열 반환, indexed_at null 포함, Authorization 헤더 전송", async () => {
    const items: LibraryItem[] = [
      {
        video_id: "v1",
        title: "준비 중 영상",
        indexed_at: null,
        added_at: "2026-05-28T00:00:00Z",
        status: "indexing",
        job_id: "job-v1",
      },
      {
        video_id: "v2",
        title: "사용 가능 영상",
        indexed_at: "2026-05-27T10:00:00Z",
        added_at: "2026-05-27T09:00:00Z",
        status: "ready",
        job_id: null,
      },
    ];
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse(200, items));

    const result = await listLibrary(TOKEN);

    expect(result).toEqual(items);
    const [url, init] = fetchSpy.mock.calls[0];
    expect(url).toBe(`${BASE}/videos`);
    expect(init?.method ?? "GET").toBe("GET");
    expect(new Headers(init?.headers).get("Authorization")).toBe(
      `Bearer ${TOKEN}`,
    );
  });

  it("빈 배열 → []", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse(200, []));

    const result = await listLibrary(TOKEN);

    expect(result).toEqual([]);
  });
});

describe("getVideoDetail", () => {
  it("200 → VideoDetail 반환 (chapters []·indexed_at null·job null)", async () => {
    const detail: VideoDetail = {
      video_id: "v1",
      title: "샘플",
      duration_sec: 600,
      indexed_at: null,
      chapters: [],
      job: null,
    };
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse(200, detail));

    const result = await getVideoDetail(TOKEN, "v1");

    expect(result).toEqual(detail);
    expect(fetchSpy.mock.calls[0][0]).toBe(`${BASE}/videos/v1`);
  });

  it("404 → ApiError (errorCode video_not_found)", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      errorEnvelope(404, "video_not_found"),
    );

    await expect(getVideoDetail(TOKEN, "missing")).rejects.toMatchObject({
      status: 404,
      errorCode: "video_not_found",
    });
  });
});

describe("removeFromLibrary", () => {
  it("204 → 정상 종료, DELETE 메서드·URL·Authorization 헤더 전송", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(null, { status: 204 }));

    await expect(removeFromLibrary(TOKEN, "v1")).resolves.toBeUndefined();

    const [url, init] = fetchSpy.mock.calls[0];
    expect(url).toBe(`${BASE}/videos/v1/library`);
    expect(init?.method).toBe("DELETE");
    expect(new Headers(init?.headers).get("Authorization")).toBe(
      `Bearer ${TOKEN}`,
    );
  });

  it("401 → ApiError throw (errorCode auth_required)", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      errorEnvelope(401, "auth_required"),
    );

    await expect(removeFromLibrary(TOKEN, "v1")).rejects.toMatchObject({
      status: 401,
      errorCode: "auth_required",
    });
  });
});

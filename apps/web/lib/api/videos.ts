import { parseApiError } from "./errors";

const BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type RegisterVideoResponse = {
  video_id: string;
  job_id: string | null;
  already_indexed: boolean;
  already_indexing: boolean;
  newly_added: boolean;
};

export type LibraryItem = {
  video_id: string;
  title: string;
  indexed_at: string | null;
  added_at: string;
};

export type Chapter = {
  chapter_index: number;
  title: string;
  start_sec: number;
  end_sec: number;
};

export type JobStatus = "pending" | "running" | "completed" | "failed";

export type JobError = {
  error_code: string;
  message: string;
  retryable: boolean;
};

export type JobInfo = {
  job_id: string;
  status: JobStatus;
  stage: string;
  stage_index: number;
  total_stages: number;
  error: JobError | null;
};

export type VideoDetail = {
  video_id: string;
  title: string;
  duration_sec: number;
  indexed_at: string | null;
  chapters: Chapter[];
  job: JobInfo | null;
};

export type RegisterVideoResult = {
  status: 200 | 201 | 202;
  body: RegisterVideoResponse;
};

function authHeader(accessToken: string): Record<string, string> {
  return { Authorization: `Bearer ${accessToken}` };
}

export async function registerVideo(
  accessToken: string,
  url: string,
): Promise<RegisterVideoResult> {
  const res = await fetch(`${BASE_URL}/videos`, {
    method: "POST",
    headers: {
      ...authHeader(accessToken),
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ url }),
  });

  if (res.status === 200 || res.status === 201 || res.status === 202) {
    const body = (await res.json()) as RegisterVideoResponse;
    return { status: res.status, body };
  }

  throw await parseApiError(res);
}

export async function listLibrary(
  accessToken: string,
): Promise<LibraryItem[]> {
  const res = await fetch(`${BASE_URL}/videos`, {
    method: "GET",
    headers: authHeader(accessToken),
  });

  if (!res.ok) {
    throw await parseApiError(res);
  }

  return (await res.json()) as LibraryItem[];
}

export async function removeFromLibrary(
  accessToken: string,
  videoId: string,
): Promise<void> {
  const res = await fetch(`${BASE_URL}/videos/${videoId}/library`, {
    method: "DELETE",
    headers: authHeader(accessToken),
  });

  // 성공 시 204 No Content(본문 없음). 그 외(예: 401)는 에러 봉투로 변환해 throw.
  if (!res.ok) {
    throw await parseApiError(res);
  }
}

export async function getVideoDetail(
  accessToken: string,
  videoId: string,
  signal?: AbortSignal,
): Promise<VideoDetail> {
  const res = await fetch(`${BASE_URL}/videos/${videoId}`, {
    method: "GET",
    headers: authHeader(accessToken),
    signal,
  });

  if (!res.ok) {
    throw await parseApiError(res);
  }

  return (await res.json()) as VideoDetail;
}

import type { Citation } from "./ask-stream";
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
  // 인덱싱 결과 상태. ready=완료, indexing=진행/대기 중, failed=실패.
  // 백엔드가 최신 job 상태로 도출해 내려준다(GET /videos).
  status: "ready" | "indexing" | "failed";
  // 진행 중(indexing) 항목의 최신 job id. 전역 JobWatcher 가 완료를 듣기 위해
  // /jobs/{job_id}/stream 을 구독하는 데 쓴다. ready/job 없으면 null.
  job_id: string | null;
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

// Ask 기록 1건. 목록이 답변 전문·근거(citations)까지 담아 재진입 시 그대로 복원한다.
// citation dict 키는 백엔드 도메인 Citation 과 일치해 캐스팅 없이 그대로 쓴다.
// error_code 가 null 이면 성공, 아니면 no_grounding/internal_error 등(answer·citations 는 null 가능).
export type AskHistoryItem = {
  ask_id: string;
  query: string;
  answer: string | null;
  citations: Citation[] | null;
  route: string | null;
  latency_ms: number;
  error_code: string | null;
  created_at: string;
};

// GET /ask/history 한 묶음. items 는 최신순(created_at DESC).
// next_cursor 가 null 이면 더 과거 기록이 없다(마지막 묶음). 값이 있으면 그대로 다음
// 요청의 cursor 파라미터로 돌려보낸다(불투명 토큰 — 내부 구조를 알 필요 없음).
export type AskHistoryPage = {
  items: AskHistoryItem[];
  next_cursor: string | null;
};

export async function listAskHistory(
  accessToken: string,
  videoId: string,
  params: { limit: number; cursor?: string | null },
): Promise<AskHistoryPage> {
  const qs = new URLSearchParams({
    video_id: videoId,
    limit: String(params.limit),
  });
  if (params.cursor) qs.set("cursor", params.cursor);

  const res = await fetch(`${BASE_URL}/ask/history?${qs}`, {
    method: "GET",
    headers: authHeader(accessToken),
  });

  if (!res.ok) {
    throw await parseApiError(res);
  }

  return (await res.json()) as AskHistoryPage;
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

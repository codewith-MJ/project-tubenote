import { parseApiError } from "./errors";

const BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const FRAME_SEPARATOR = "\n\n";
const EVENT_PREFIX = "event:";
const DATA_PREFIX = "data:";
const COMMENT_PREFIX = ":";

export type StageEvent = {
  stage: string;
  stage_index: number;
  total_stages: number;
};

export type CompletedEvent = {
  job_id: string;
  indexed_at: string | null;
};

export type JobErrorEvent = {
  error_code: string;
  message: string;
  retryable: boolean;
};

export type JobStreamHandlers = {
  onStage: (event: StageEvent) => void;
  onCompleted: (event: CompletedEvent) => void;
  onError: (event: JobErrorEvent) => void;
};

function authHeader(accessToken: string): Record<string, string> {
  return { Authorization: `Bearer ${accessToken}` };
}

function parseFrame(frame: string): { event: string; data: string } | null {
  let event = "";
  let data = "";
  for (const line of frame.split("\n")) {
    if (line.startsWith(EVENT_PREFIX)) {
      event = line.slice(EVENT_PREFIX.length).trim();
    } else if (line.startsWith(DATA_PREFIX)) {
      data = line.slice(DATA_PREFIX.length).trim();
    }
    // 그 외(": keepalive" 등 주석 라인)는 무시
  }

  if (event.length === 0) {
    return null;
  }
  return { event, data };
}

function dispatch(
  event: string,
  data: string,
  handlers: JobStreamHandlers,
): void {
  const payload = data.length > 0 ? JSON.parse(data) : {};
  if (event === "stage_started") {
    handlers.onStage(payload as StageEvent);
  } else if (event === "completed") {
    handlers.onCompleted(payload as CompletedEvent);
  } else if (event === "error") {
    handlers.onError(payload as JobErrorEvent);
  }
}

export async function streamJobProgress(
  accessToken: string,
  jobId: string,
  handlers: JobStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`${BASE_URL}/jobs/${jobId}/stream`, {
    method: "GET",
    headers: authHeader(accessToken),
    signal,
  });

  if (!res.ok || res.body === null) {
    throw await parseApiError(res);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    let chunk: ReadableStreamReadResult<Uint8Array>;
    try {
      chunk = await reader.read();
    } catch (err) {
      // abort 는 의도된 중단이므로 조용히 종료, 그 외 예외는 재throw
      if (signal?.aborted) {
        return;
      }
      throw err;
    }
    if (chunk.done) {
      return;
    }

    buffer += decoder.decode(chunk.value, { stream: true });

    let separatorIndex = buffer.indexOf(FRAME_SEPARATOR);
    while (separatorIndex !== -1) {
      const rawFrame = buffer.slice(0, separatorIndex);
      buffer = buffer.slice(separatorIndex + FRAME_SEPARATOR.length);

      const trimmed = rawFrame.trim();
      if (trimmed.length > 0 && !trimmed.startsWith(COMMENT_PREFIX)) {
        const parsed = parseFrame(rawFrame);
        if (parsed !== null) {
          dispatch(parsed.event, parsed.data, handlers);
        }
      }

      if (signal?.aborted) {
        await reader.cancel();
        return;
      }

      separatorIndex = buffer.indexOf(FRAME_SEPARATOR);
    }
  }
}

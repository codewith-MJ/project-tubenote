import { consumeSseStream } from "./sse";

const BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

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

  await consumeSseStream(
    res,
    (event, data) => dispatch(event, data, handlers),
    signal,
  );
}

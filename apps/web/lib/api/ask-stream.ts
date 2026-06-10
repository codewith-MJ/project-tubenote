import { consumeSseStream } from "./sse";

const BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Citation = {
  chunk_id: string;
  quote: string;
  anchor_sec: number;
};

export type AskDoneEvent = {
  route: string;
  citations: Citation[];
  latency_ms: number;
};

export type AskErrorEvent = {
  error_code: string;
  message: string;
  retryable: boolean;
};

export type AskParams = {
  videoId: string;
  query: string;
};

export type AskStreamHandlers = {
  onDelta: (text: string) => void;
  onDone: (event: AskDoneEvent) => void;
  onError: (event: AskErrorEvent) => void;
};

function authHeader(accessToken: string): Record<string, string> {
  return { Authorization: `Bearer ${accessToken}` };
}

function dispatch(
  event: string,
  data: string,
  handlers: AskStreamHandlers,
): void {
  const payload = data.length > 0 ? JSON.parse(data) : {};
  if (event === "delta") {
    handlers.onDelta((payload as { text: string }).text);
  } else if (event === "done") {
    handlers.onDone(payload as AskDoneEvent);
  } else if (event === "error") {
    handlers.onError(payload as AskErrorEvent);
  }
}

export async function streamAsk(
  accessToken: string,
  params: AskParams,
  handlers: AskStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`${BASE_URL}/ask`, {
    method: "POST",
    headers: {
      ...authHeader(accessToken),
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ video_id: params.videoId, query: params.query }),
    signal,
  });

  await consumeSseStream(
    res,
    (event, data) => dispatch(event, data, handlers),
    signal,
  );
}

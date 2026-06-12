import { parseApiError } from "./errors";

const FRAME_SEPARATOR = "\n\n";
const EVENT_PREFIX = "event:";
const DATA_PREFIX = "data:";
const COMMENT_PREFIX = ":";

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

/**
 * SSE 응답을 소비해 프레임 단위로 onFrame 을 호출한다.
 * fetch 는 호출부가 수행하고(엔드포인트별 URL·메서드·헤더·바디 상이),
 * 여기서는 fetch 이후의 공통 처리만 담당: res.ok 검사·reader 루프·
 * `\n\n` 프레임 분리·keepalive 주석 스킵·abort.
 * JSON 파싱과 event 명 분기는 onFrame 안에서 호출부가 책임진다.
 */
export async function consumeSseStream(
  res: Response,
  onFrame: (event: string, data: string) => void,
  signal?: AbortSignal,
): Promise<void> {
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
          onFrame(parsed.event, parsed.data);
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

"use client";

import { MessageCircleQuestion, Send } from "lucide-react";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
} from "react";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { Citation } from "@/lib/api/ask-stream";
import { messageForErrorCode } from "@/lib/api/error-messages";
import {
  buildRenderEntries,
  type RenderEntry,
} from "@/lib/ask-history-to-messages";
import { formatTimestamp } from "@/lib/format";
import { useAsk, type AskMessage } from "@/lib/hooks/use-ask";
import { useAskHistory } from "@/lib/hooks/use-ask-history";

type AskPanelProps = {
  videoId: string;
  // 인덱싱 완료 여부. false 면 입력을 막고 안내만 노출한다.
  ready: boolean;
  // citation 칩 클릭 시 해당 초로 점프(실연결은 F6에서 플레이어에 배선).
  onSeek: (sec: number) => void;
};

const READY_HINT = "영상에 질문하면 정확한 구간과 함께 답해드릴게요!";
const NOT_READY_HINT = "영상 분석이 끝나면 질문할 수 있어요";

// 바닥에서 이 거리(px) 이내면 "맨 아래를 보고 있다"고 보고 자동 스크롤을 유지한다.
const BOTTOM_PIN_THRESHOLD_PX = 80;

export function AskPanel({ videoId, ready, onSeek }: AskPanelProps) {
  const { messages, ask, isStreaming } = useAsk(videoId);
  const {
    items: historyItems,
    isLoading: historyLoading,
    error: historyError,
  } = useAskHistory(videoId);
  const [draft, setDraft] = useState<string>("");

  // 과거 기록(오래된 것 위)과 라이브 메시지(아래)를 하나의 렌더 스트림으로 합치고,
  // 날짜 경계마다 구분선을 넣을 수 있도록 dateKey/label 을 부여한다(순수 함수).
  const entries = useMemo(
    () => buildRenderEntries(historyItems, messages, new Date()),
    [historyItems, messages],
  );

  // 메시지 갱신 시 맨 아래로 따라가되, 사용자가 위로 스크롤해 이전 내용을 읽는 중이면
  // 강제로 끌어내리지 않는다(pin 해제). 스트리밍 델타마다 messages 가 새 배열이라
  // effect 가 매 델타에 재실행된다.
  const scrollRef = useRef<HTMLDivElement>(null);
  const pinnedRef = useRef<boolean>(true);

  function handleScroll() {
    const el = scrollRef.current;
    if (!el) return;
    const distanceFromBottom =
      el.scrollHeight - el.scrollTop - el.clientHeight;
    pinnedRef.current = distanceFromBottom < BOTTOM_PIN_THRESHOLD_PX;
  }

  // entries.length 의존성으로 첫 히스토리 로드(0→N) 시에도 1회 바닥 스냅 = 초기 위치 최신.
  // pinnedRef 가드는 유지한다 — U2(위로 스크롤 prepend) 때 사용자는 스크롤업 상태(pinned=false)라
  // 바닥으로 끌려가지 않는다(앵커링과 비충돌). 가드 제거 금지.
  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !pinnedRef.current) return;
    el.scrollTop = el.scrollHeight;
  }, [entries.length, messages]);

  const canSend = ready && !isStreaming && draft.trim().length > 0;

  function submit() {
    if (!canSend) return;
    ask(draft);
    setDraft("");
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    submit();
  }

  // Enter 전송, Shift+Enter 줄바꿈.
  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submit();
    }
  }

  return (
    <div className="border-border bg-card flex h-full min-h-0 flex-col rounded-lg border">
      <div className="border-border flex items-center gap-2 border-b px-4 py-3">
        <MessageCircleQuestion
          className="text-brand-red size-4 shrink-0"
          aria-hidden="true"
        />
        <h2 className="text-foreground text-sm font-semibold">질문하기</h2>
      </div>

      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="flex-1 space-y-3 overflow-y-auto px-4 py-4"
      >
        {/* 기록 불러오기 실패는 비차단 — 배너만 위에 얹고 입력·새 질문은 막지 않는다. */}
        {historyError && (
          <p className="text-muted-foreground text-xs">
            이전 기록을 불러오지 못했어요.
          </p>
        )}
        {historyLoading && entries.length === 0 ? (
          <HistorySkeleton />
        ) : entries.length === 0 ? (
          <p className="text-muted-foreground text-sm">
            {ready ? READY_HINT : NOT_READY_HINT}
          </p>
        ) : (
          renderEntries(entries, onSeek)
        )}
      </div>

      <form onSubmit={handleSubmit} className="border-border border-t p-3">
        <div className="flex items-end gap-2">
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={handleKeyDown}
            disabled={!ready || isStreaming}
            rows={1}
            placeholder={ready ? "영상에 대해 물어보세요" : NOT_READY_HINT}
            aria-label="질문 입력"
            className="border-input bg-background placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-ring/50 max-h-32 min-h-9 flex-1 resize-none rounded-lg border px-3 py-2 text-sm outline-none focus-visible:ring-3 disabled:opacity-50"
          />
          <Button
            type="submit"
            size="icon"
            disabled={!canSend}
            aria-label="질문 보내기"
          >
            <Send aria-hidden="true" />
          </Button>
        </div>
      </form>
    </div>
  );
}

// 렌더 스트림을 순회하며 dateKey 가 직전과 달라질 때만 날짜 구분선을 끼운다.
// 같은 날(예: 오늘 작성한 과거 기록 + 라이브)은 같은 dateKey 라 경계가 안 생긴다.
function renderEntries(
  entries: RenderEntry[],
  onSeek: (sec: number) => void,
): ReactNode[] {
  const nodes: ReactNode[] = [];
  let prevDateKey: string | null = null;
  for (const entry of entries) {
    if (entry.dateKey !== prevDateKey) {
      nodes.push(
        <DateSeparator key={`sep-${entry.dateKey}`} label={entry.label} />,
      );
      prevDateKey = entry.dateKey;
    }
    nodes.push(
      <MessageItem
        key={entry.message.id}
        message={entry.message}
        onSeek={onSeek}
      />,
    );
  }
  return nodes;
}

function DateSeparator({ label }: { label: string }) {
  return (
    <div
      role="separator"
      className="text-muted-foreground py-1 text-center text-xs"
    >
      {label}
    </div>
  );
}

// 기록을 처음 불러오는 동안 보여 줄 자리표시. 좌/우 정렬을 번갈아 채팅 형태를 흉내 낸다.
function HistorySkeleton() {
  return (
    <div className="space-y-3" aria-hidden="true">
      <div className="flex justify-end">
        <Skeleton className="h-12 w-3/5 rounded-lg" />
      </div>
      <div className="flex justify-start">
        <Skeleton className="h-16 w-4/5 rounded-lg" />
      </div>
      <div className="flex justify-end">
        <Skeleton className="h-12 w-1/2 rounded-lg" />
      </div>
    </div>
  );
}

function MessageItem({
  message,
  onSeek,
}: {
  message: AskMessage;
  onSeek: (sec: number) => void;
}) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="bg-primary text-primary-foreground after:border-l-primary relative max-w-[85%] rounded-lg px-3 py-2 text-sm whitespace-pre-wrap after:absolute after:bottom-2 after:-right-1.5 after:h-0 after:w-0 after:border-y-[6px] after:border-l-[7px] after:border-y-transparent after:content-['']">
          {message.content}
        </div>
      </div>
    );
  }

  return (
    <div className="flex justify-start">
      <div className="bg-muted text-foreground after:border-r-muted relative max-w-[85%] rounded-lg px-3 py-2 text-sm after:absolute after:bottom-2 after:-left-1.5 after:h-0 after:w-0 after:border-y-[6px] after:border-r-[7px] after:border-y-transparent after:content-['']">
        <AssistantBody message={message} onSeek={onSeek} />
      </div>
    </div>
  );
}

function AssistantBody({
  message,
  onSeek,
}: {
  message: Extract<AskMessage, { role: "assistant" }>;
  onSeek: (sec: number) => void;
}) {
  if (message.status === "error") {
    return (
      <p role="alert" className="text-destructive">
        {messageForErrorCode(message.errorCode ?? "internal_error")}
      </p>
    );
  }

  // 첫 토큰이 오기 전(본문 비어 있고 스트리밍 중)에는 정적 커서 대신 "작성 중" 점 애니메이션을
  // 보여 준다 — 검색·생성 지연 동안 멈춘 듯 보이지 않게.
  if (message.status === "streaming" && message.content.length === 0) {
    return <TypingIndicator />;
  }

  return (
    <>
      <p className="whitespace-pre-wrap">
        {message.content}
        {message.status === "streaming" && (
          <span
            className="bg-muted-foreground ml-0.5 inline-block h-3.5 w-0.5 animate-pulse align-text-bottom"
            aria-hidden="true"
          />
        )}
      </p>
      {message.status === "done" && message.citations.length > 0 && (
        <CitationChips citations={message.citations} onSeek={onSeek} />
      )}
    </>
  );
}

// 답변 생성 대기 중 표시. 점 3개가 순차적으로 튀어 "작성 중"임을 알린다.
function TypingIndicator() {
  return (
    <div
      className="flex items-center gap-1 py-0.5"
      role="status"
      aria-label="답변을 작성하고 있어요"
    >
      {[0, 150, 300].map((delay) => (
        <span
          key={delay}
          className="bg-muted-foreground size-1.5 animate-bounce rounded-full"
          style={{ animationDelay: `${delay}ms` }}
          aria-hidden="true"
        />
      ))}
    </div>
  );
}

function CitationChips({
  citations,
  onSeek,
}: {
  citations: Citation[];
  onSeek: (sec: number) => void;
}) {
  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {citations.map((citation, index) => (
        <button
          key={`${citation.chunk_id}-${index}`}
          type="button"
          onClick={() => onSeek(citation.anchor_sec)}
          aria-label={`${formatTimestamp(citation.anchor_sec)} 구간으로 이동`}
          className="border-border bg-background text-muted-foreground hover:border-brand-red hover:text-brand-red inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium tabular-nums transition-colors"
        >
          {formatTimestamp(citation.anchor_sec)}
        </button>
      ))}
    </div>
  );
}

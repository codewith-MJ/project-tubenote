"use client";

import { MessageCircleQuestion, Send } from "lucide-react";
import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";

import { Button } from "@/components/ui/button";
import type { Citation } from "@/lib/api/ask-stream";
import { messageForErrorCode } from "@/lib/api/error-messages";
import { formatTimestamp } from "@/lib/format";
import { useAsk, type AskMessage } from "@/lib/hooks/use-ask";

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
  const [draft, setDraft] = useState<string>("");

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

  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !pinnedRef.current) return;
    el.scrollTop = el.scrollHeight;
  }, [messages]);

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
        {messages.length === 0 ? (
          <p className="text-muted-foreground text-sm">
            {ready ? READY_HINT : NOT_READY_HINT}
          </p>
        ) : (
          messages.map((message) => (
            <MessageItem key={message.id} message={message} onSeek={onSeek} />
          ))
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

"use client";

import { MessageCircleQuestion, RotateCw, Send, TriangleAlert } from "lucide-react";
import {
  useEffect,
  useLayoutEffect,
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
import {
  isRetryableErrorCode,
  messageForErrorCode,
} from "@/lib/api/error-messages";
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

// 맨 위에서 이 거리(px) 이내로 스크롤하면 과거 기록 다음 묶음을 미리 불러온다.
// pin 임계값과 분리한다 — pin 은 "바닥에 붙었나" 판정이라 작을수록 정확하고,
// 이쪽은 끝에 닿기 전 미리 로드(load-ahead)해 빈 화면 대기를 줄이려 여유를 둔다.
const TOP_LOAD_THRESHOLD_PX = 100;

// 과거 묶음 로딩이 이 시간(ms)을 넘길 때만 "불러오는 중" 인디케이터를 띄운다(지연 표시).
// 데이터가 그보다 빨리 오면 인디케이터가 아예 안 떠, 짧게 떴다 사라지는 깜빡임을 없앤다.
const LOADER_DELAY_MS = 250;

export function AskPanel({ videoId, ready, onSeek }: AskPanelProps) {
  const { messages, ask, isStreaming } = useAsk(videoId);
  const {
    items: historyItems,
    isLoading: historyLoading,
    error: historyError,
    hasNextPage,
    fetchNextPage,
    isFetchingNextPage,
  } = useAskHistory(videoId);
  const [draft, setDraft] = useState<string>("");
  // 로딩 인디케이터 지연 표시 상태(아래 useEffect 가 LOADER_DELAY_MS 경과 시 켠다).
  const [showLoader, setShowLoader] = useState<boolean>(false);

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

  // prepend 직전 scrollHeight 를 기록해 뒀다가, 과거 묶음이 붙은 뒤 그만큼 scrollTop 을
  // 내려 보던 위치를 고정한다(앵커링). null = 보정 대기 없음 — 별도 플래그 대신 이 값 자체가
  // 대기 신호다.
  const prevScrollHeightRef = useRef<number | null>(null);

  function handleScroll() {
    const el = scrollRef.current;
    if (!el) return;
    const distanceFromBottom =
      el.scrollHeight - el.scrollTop - el.clientHeight;
    pinnedRef.current = distanceFromBottom < BOTTOM_PIN_THRESHOLD_PX;

    // 맨 위 근처 + 더 있음 + 진행 중 아님 → 과거 기록 한 묶음 prepend.
    // void 는 부동 프라미스 lint 억제일 뿐 에러를 삼키지 않는다 — 실패는 useAskHistory 의
    // error 로 전달돼 배너로 노출되고 hasNextPage 가 유지돼 재시도된다.
    if (
      el.scrollTop < TOP_LOAD_THRESHOLD_PX &&
      hasNextPage &&
      !isFetchingNextPage
    ) {
      prevScrollHeightRef.current = el.scrollHeight;
      void fetchNextPage();
    }
  }

  // entries.length 의존성으로 첫 히스토리 로드(0→N) 시에도 1회 바닥 스냅 = 초기 위치 최신.
  // pinnedRef 가드는 유지한다 — U2(위로 스크롤 prepend) 때 사용자는 스크롤업 상태(pinned=false)라
  // 바닥으로 끌려가지 않는다(앵커링과 비충돌). 가드 제거 금지.
  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !pinnedRef.current) return;
    el.scrollTop = el.scrollHeight;
  }, [entries.length, messages]);

  // historyItems 가 늘어난 경우 = 과거 묶음 prepend (라이브 메시지는 messages 로 들어오므로
  // historyItems 증가는 prepend 뿐). 위에 붙은 높이만큼 scrollTop 을 내려 보던 위치를 고정한다.
  // useLayoutEffect 로 페인트 전에 보정해 깜빡임을 없앤다. 보정 후 ref 를 비워 prepend 와 무관한
  // historyItems 변화(예: 계정 전환 refetch)에 stale delta 가 재적용되지 않게 한다.
  //
  // 전제: 스크롤 컨테이너에 `overflow-anchor: none` 필수. 안 그러면 브라우저 기본 스크롤
  // 앵커링이 prepend 를 먼저 보정(scrollTop 자동 증가)한 위에 이 delta 가 또 더해져 이중
  // 보정→바닥으로 clamp 된다(실측: before 가 옛 바닥값으로 들어옴).
  //
  // 알려진 한계: 위로 스크롤해 과거를 부르는 중에 동시에 바닥에서 답변이 스트리밍되면
  // 라이브 메시지가 scrollHeight 를 키워 delta 가 과대 계산돼 화면이 살짝 위로 튄다. 드문
  // 조합이라 경계 노드 기준 앵커링(복잡도 큼)은 보류한다.
  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (!el || prevScrollHeightRef.current === null) return;
    el.scrollTop = el.scrollTop + (el.scrollHeight - prevScrollHeightRef.current);
    prevScrollHeightRef.current = null;
  }, [historyItems.length]);

  // isFetchingNextPage 가 LOADER_DELAY_MS 넘게 지속될 때만 인디케이터를 켠다. 그 전에 끝나면
  // 타이머가 취소돼 인디케이터가 아예 안 뜬다 → 짧게 떴다 사라지는 깜빡임 제거.
  // set-state-in-effect 는 이 패턴(로딩 상태→지연 타이머→1회 전환)에서 의도된 것이라 끈다.
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (!isFetchingNextPage) {
      setShowLoader(false);
      return;
    }
    const timer = setTimeout(() => setShowLoader(true), LOADER_DELAY_MS);
    return () => clearTimeout(timer);
  }, [isFetchingNextPage]);
  /* eslint-enable react-hooks/set-state-in-effect */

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

      <div className="relative min-h-0 flex-1">
        {/* 위로 스크롤해 과거 묶음을 불러오는 중 — 스크롤 흐름 밖(absolute)에 띄운다.
            in-flow 면 나타날 때 자기 높이만큼 콘텐츠를 밀어 prepend 가 살짝 튀므로,
            scrollHeight 에 영향 주지 않게 오버레이로 둔다. */}
        {showLoader && (
          <p
            className="text-muted-foreground bg-card pointer-events-none absolute inset-x-0 top-0 z-10 py-1 text-center text-xs"
            role="status"
          >
            이전 기록 불러오는 중…
          </p>
        )}
        <div
          ref={scrollRef}
          onScroll={handleScroll}
          // overflow-anchor:none — 브라우저 기본 스크롤 앵커링을 끄고 위 useLayoutEffect 의
          // 수동 보정만 단일 출처로 둔다(둘 다면 prepend 가 이중 보정돼 바닥으로 튐).
          className="[overflow-anchor:none] h-full space-y-3 overflow-y-auto px-4 py-4"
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
            renderEntries(entries, onSeek, ask, isStreaming)
          )}
        </div>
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
  onRetry: (query: string) => void,
  isStreaming: boolean,
): ReactNode[] {
  const nodes: ReactNode[] = [];
  let prevDateKey: string | null = null;
  // 에러 말풍선의 본문은 비어 있으므로, 재시도는 직전 user 메시지의 content 로 재질문한다.
  // separator 엔트리는 건너뛰고 user 메시지에서만 갱신한다.
  let lastUserContent: string | undefined;
  for (const entry of entries) {
    if (entry.dateKey !== prevDateKey) {
      nodes.push(
        <DateSeparator key={`sep-${entry.dateKey}`} label={entry.label} />,
      );
      prevDateKey = entry.dateKey;
    }
    if (entry.message.role === "user") {
      lastUserContent = entry.message.content;
    }
    nodes.push(
      <MessageItem
        key={entry.message.id}
        message={entry.message}
        onSeek={onSeek}
        onRetry={onRetry}
        retryQuery={lastUserContent}
        isStreaming={isStreaming}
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
  onRetry,
  retryQuery,
  isStreaming,
}: {
  message: AskMessage;
  onSeek: (sec: number) => void;
  onRetry: (query: string) => void;
  retryQuery: string | undefined;
  isStreaming: boolean;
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
        <AssistantBody
          message={message}
          onSeek={onSeek}
          onRetry={onRetry}
          retryQuery={retryQuery}
          isStreaming={isStreaming}
        />
      </div>
    </div>
  );
}

function AssistantBody({
  message,
  onSeek,
  onRetry,
  retryQuery,
  isStreaming,
}: {
  message: Extract<AskMessage, { role: "assistant" }>;
  onSeek: (sec: number) => void;
  onRetry: (query: string) => void;
  retryQuery: string | undefined;
  isStreaming: boolean;
}) {
  if (message.status === "error") {
    const code = message.errorCode ?? "internal_error";
    // 재시도 가능 + 재질문할 직전 user content 가 있을 때만 버튼 노출. 스트림 진행 중엔
    // 비활성(이중 제출 방지). retryQuery !== undefined 가 string 으로 좁혀 준다.
    const retryHandler =
      isRetryableErrorCode(code) && retryQuery !== undefined
        ? () => onRetry(retryQuery)
        : null;
    return (
      <div role="alert" className="text-muted-foreground flex flex-col gap-1">
        <p className="flex items-start gap-1.5">
          <TriangleAlert
            className="text-destructive mt-0.5 size-3.5 shrink-0"
            aria-hidden="true"
          />
          <span>{messageForErrorCode(code)}</span>
        </p>
        {retryHandler && (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={isStreaming}
            onClick={retryHandler}
            className="text-muted-foreground hover:text-foreground -ml-1.5 self-start hover:bg-foreground/5"
          >
            <RotateCw aria-hidden="true" />
            다시 시도
          </Button>
        )}
      </div>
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

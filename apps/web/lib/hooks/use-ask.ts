"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { streamAsk, type Citation } from "@/lib/api/ask-stream";
import { ApiError } from "@/lib/api/errors";
import { useSession } from "@/lib/hooks/use-session";

export type AssistantStatus = "streaming" | "done" | "error";

export type AskMessage =
  | { id: string; role: "user"; content: string }
  | {
      id: string;
      role: "assistant";
      content: string;
      citations: Citation[];
      // 에러 "코드"만 저장한다 — 사용자 노출 한국어 매핑은 패널(F4) 책임.
      errorCode: string | null;
      status: AssistantStatus;
    };

type AskState = {
  messages: AskMessage[];
  ask: (query: string) => void;
  isStreaming: boolean;
};

// ApiError 가 아닌 throw(네트워크 단절 등)에 붙일 코드. 패널이 흡수한다.
const NETWORK_ERROR_CODE = "network_error";

// id 일치하는 assistant 메시지에만 변환을 적용하는 순수 helper.
function updateAssistant(
  messages: AskMessage[],
  id: string,
  fn: (m: Extract<AskMessage, { role: "assistant" }>) => AskMessage,
): AskMessage[] {
  return messages.map((m) => (m.role === "assistant" && m.id === id ? fn(m) : m));
}

// SSE 로 /ask 답변을 스트리밍해 채팅형 messages 상태로 관리한다.
// 단발·휘발성(Phase 1): 새로고침 시 대화 소멸, 멀티턴은 Phase 3.
export function useAsk(videoId: string): AskState {
  const { session } = useSession();
  const accessToken = session?.access_token ?? null;

  const [messages, setMessages] = useState<AskMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState<boolean>(false);

  // 동기 잠금(재질문 차단)·진행 중 스트림 취소·메시지 id 발번용 ref.
  const streamingRef = useRef<boolean>(false);
  const controllerRef = useRef<AbortController | null>(null);
  const idRef = useRef<number>(0);
  const nextId = (): string => `m${idRef.current++}`;

  // 영상이 바뀌면(같은 컴포넌트 재사용 시) 이전 대화·진행 스트림을 정리한다.
  // React 권장 패턴: prop 변경 시 렌더 중 state 조정(effect+setState 회피).
  const [trackedVideoId, setTrackedVideoId] = useState<string>(videoId);
  if (videoId !== trackedVideoId) {
    setTrackedVideoId(videoId);
    setMessages([]);
    setIsStreaming(false);
  }

  const ask = useCallback(
    (rawQuery: string) => {
      const query = rawQuery.trim();
      if (query.length === 0) return;
      if (streamingRef.current) return; // 스트리밍 중 재질문 잠금
      if (accessToken === null) return; // 인증된 라우트 전제(패널이 입력 비활성)

      const assistantId = nextId();
      setMessages((prev) => [
        ...prev,
        { id: nextId(), role: "user", content: query },
        {
          id: assistantId,
          role: "assistant",
          content: "",
          citations: [],
          errorCode: null,
          status: "streaming",
        },
      ]);
      streamingRef.current = true;
      setIsStreaming(true);

      const controller = new AbortController();
      controllerRef.current = controller;

      streamAsk(
        accessToken,
        { videoId, query },
        {
          onDelta: (text) => {
            if (controller.signal.aborted) return;
            setMessages((prev) =>
              updateAssistant(prev, assistantId, (m) => ({
                ...m,
                content: m.content + text,
              })),
            );
          },
          onDone: (event) => {
            if (controller.signal.aborted) return;
            setMessages((prev) =>
              updateAssistant(prev, assistantId, (m) => ({
                ...m,
                citations: event.citations,
                status: "done",
              })),
            );
          },
          onError: (event) => {
            if (controller.signal.aborted) return;
            // 근거 없는 답 노출 금지: 흘린 본문을 폐기하고 에러만 남긴다.
            setMessages((prev) =>
              updateAssistant(prev, assistantId, (m) => ({
                ...m,
                content: "",
                citations: [],
                errorCode: event.error_code,
                status: "error",
              })),
            );
          },
        },
        controller.signal,
      )
        .catch((err: unknown) => {
          if (controller.signal.aborted) return;
          const errorCode =
            err instanceof ApiError ? err.errorCode : NETWORK_ERROR_CODE;
          setMessages((prev) =>
            updateAssistant(prev, assistantId, (m) => ({
              ...m,
              content: "",
              errorCode,
              status: "error",
            })),
          );
        })
        .finally(() => {
          if (controller.signal.aborted) return;
          streamingRef.current = false;
          setIsStreaming(false);
        });
    },
    [accessToken, videoId],
  );

  // 영상 전환·언마운트 시 진행 중 스트림을 취소한다. videoId 가 바뀌면 React 가
  // 이전 effect 의 cleanup 을 먼저 실행해 직전 영상의 스트림을 끊는다(ref 변경은
  // 렌더가 아닌 effect 안에서 — react-hooks/refs).
  useEffect(
    () => () => {
      controllerRef.current?.abort();
      controllerRef.current = null;
      streamingRef.current = false;
    },
    [videoId],
  );

  return { messages, ask, isStreaming };
}

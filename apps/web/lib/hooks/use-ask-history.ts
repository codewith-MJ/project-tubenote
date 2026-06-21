"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { ApiError } from "@/lib/api/errors";
import { listAskHistory, type AskHistoryItem } from "@/lib/api/videos";
import { useSession } from "@/lib/hooks/use-session";

// 한 묶음 크기. 백엔드 기본(20)과 맞춘다.
const PAGE_LIMIT = 20;

// 영상별 Ask 기록 쿼리키. 사용자별로 스코프한다(use-library 와 동일). 캐시 무효화·폐기 쪽에서도
// 같은 키를 써야 하므로 헬퍼로 노출한다(매직 배열 중복 방지).
export function askHistoryQueryKey(
  userId: string | null,
  videoId: string,
): (string | null)[] {
  return ["ask-history", userId, videoId];
}

type AskHistoryState = {
  // 오래된 것 → 최신 순(화면 표시 순서).
  items: AskHistoryItem[];
  isLoading: boolean;
  error: ApiError | null;
  // 아래 셋은 U2(무한 스크롤)용 배관. U1 은 노출만 하고 트리거는 걸지 않는다.
  hasNextPage: boolean;
  fetchNextPage: () => Promise<unknown>;
  isFetchingNextPage: boolean;
};

// 영상별 Ask 기록을 keyset 커서로 역방향(과거로) 페이징한다. 재진입 시 과거 Q&A 를
// 단일 스트림으로 복원하는 유일한 경로. 새 질문은 라이브(useAsk)로만 반영하므로
// staleTime: Infinity 로 자동 재요청을 끄고, 영상 전환 시 remount 로만 새로 로드한다.
export function useAskHistory(videoId: string): AskHistoryState {
  const { session, isLoading: sessionLoading } = useSession();
  const accessToken = session?.access_token ?? null;
  const userId = session?.user?.id ?? null;

  const query = useInfiniteQuery({
    // 계정 전환 시 새 토큰으로 새로 fetch(키에 userId 포함).
    queryKey: askHistoryQueryKey(userId, videoId),
    // 토큰은 queryFn 클로저로 주입. enabled 가 세션 확정·인증을 보장하므로 여기서 accessToken 은 항상 존재.
    queryFn: ({ pageParam }) =>
      listAskHistory(accessToken as string, videoId, {
        limit: PAGE_LIMIT,
        cursor: pageParam,
      }),
    initialPageParam: null as string | null,
    // null 이 아닌 undefined 여야 hasNextPage=false 가 된다.
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: !sessionLoading && accessToken !== null && userId !== null,
    staleTime: Infinity,
  });

  // BE 는 newest-first 로 과거를 향해 페이징한다. 화면은 oldest-top 이므로 페이지 배열과
  // 각 페이지 항목을 모두 역순으로 평탄화한다. reverse() 는 변형 연산이라 캐시 보호를 위해
  // slice() 후 뒤집는다. 참조 안정성을 위해 pages 가 바뀔 때만 재계산.
  const items = useMemo(
    () =>
      (query.data?.pages ?? [])
        .slice()
        .reverse()
        .flatMap((page) => page.items.slice().reverse()),
    [query.data?.pages],
  );

  // ApiError(서버 응답 오류)만 노출하고, 그 외(네트워크 등)는 삼키지 않고 상위로 재throw.
  if (query.error && !(query.error instanceof ApiError)) {
    throw query.error;
  }

  return {
    items,
    isLoading: query.isPending,
    error: query.error as ApiError | null,
    hasNextPage: query.hasNextPage,
    fetchNextPage: query.fetchNextPage,
    isFetchingNextPage: query.isFetchingNextPage,
  };
}

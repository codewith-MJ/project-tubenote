"use client";

import { useQuery } from "@tanstack/react-query";

import { listLibrary, type LibraryItem } from "@/lib/api/videos";
import { ApiError } from "@/lib/api/errors";
import { useSession } from "@/lib/hooks/use-session";

type LibraryState = {
  items: LibraryItem[];
  isLoading: boolean;
  error: ApiError | null;
  refetch: () => Promise<unknown>;
};

export const LIBRARY_QUERY_KEY = ["library"] as const;

export function useLibrary(): LibraryState {
  const { session, isLoading: sessionLoading } = useSession();
  const accessToken = session?.access_token ?? null;
  const userId = session?.user?.id ?? null;

  const query = useQuery({
    // 키를 사용자별로 스코프한다. 계정을 바꾸면 키가 달라져 새 토큰으로 새로 fetch 하고,
    // 이전 계정의 라이브러리가 새 계정에 노출되지 않는다. 정적 키였을 때는 계정 전환 뒤에도
    // 같은 키라 stale 토큰으로 요청이 나가 401 이 나거나 직전 계정 데이터가 잠깐 보였다.
    queryKey: [...LIBRARY_QUERY_KEY, userId],
    // 토큰은 queryFn 클로저로 주입한다. enabled로 세션 확정 전·미인증 시
    // 요청을 막으므로 이 시점 accessToken·userId는 항상 존재한다.
    queryFn: () => listLibrary(accessToken as string),
    enabled: !sessionLoading && accessToken !== null && userId !== null,
  });

  // ApiError(서버 응답 오류)만 error 상태로 노출한다. 네트워크 실패 등
  // 예상치 못한 에러는 삼키지 않고 다시 throw해 상위 에러 경계로 전파한다.
  if (query.error && !(query.error instanceof ApiError)) {
    throw query.error;
  }

  return {
    items: query.data ?? [],
    isLoading: query.isPending,
    error: query.error as ApiError | null,
    refetch: query.refetch,
  };
}

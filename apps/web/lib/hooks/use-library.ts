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

  const query = useQuery({
    queryKey: LIBRARY_QUERY_KEY,
    // 토큰은 queryFn 클로저로 주입한다. enabled로 세션 확정 전·미인증 시
    // 요청을 막으므로 이 시점 accessToken은 항상 존재한다.
    queryFn: () => listLibrary(accessToken as string),
    enabled: !sessionLoading && accessToken !== null,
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

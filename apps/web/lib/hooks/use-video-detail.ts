"use client";

import { useQuery } from "@tanstack/react-query";

import { getVideoDetail, type VideoDetail } from "@/lib/api/videos";
import { ApiError } from "@/lib/api/errors";
import { useSession } from "@/lib/hooks/use-session";

type VideoDetailState = {
  video: VideoDetail | null;
  isLoading: boolean;
  error: ApiError | null;
  refetch: () => Promise<unknown>;
};

export function videoDetailQueryKey(videoId: string): [string, string] {
  return ["video-detail", videoId];
}

export function useVideoDetail(videoId: string): VideoDetailState {
  const { session, isLoading: sessionLoading } = useSession();
  const accessToken = session?.access_token ?? null;

  const query = useQuery({
    queryKey: videoDetailQueryKey(videoId),
    // 토큰은 queryKey가 아닌 queryFn 클로저로 주입한다 (토큰 갱신 시
    // 캐시가 깨지지 않도록). enabled로 세션 확정 전·미인증 시 요청을 막으므로
    // 이 시점 accessToken은 항상 존재한다.
    queryFn: ({ signal }) => getVideoDetail(accessToken as string, videoId, signal),
    enabled: !sessionLoading && accessToken !== null,
  });

  // ApiError(서버 응답 오류)만 error 상태로 노출한다. 네트워크 실패 등
  // 예상치 못한 에러는 삼키지 않고 다시 throw해 상위 에러 경계로 전파한다.
  if (query.error && !(query.error instanceof ApiError)) {
    throw query.error;
  }

  return {
    video: query.data ?? null,
    // 데이터가 아직 없을 때만 true (세션 로딩·첫 로드·영상 변경). 배경 refetch는
    // 데이터가 남아 있어 false → 스켈레톤 깜빡임 없음.
    isLoading: query.isPending,
    error: query.error as ApiError | null,
    refetch: query.refetch,
  };
}

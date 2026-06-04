"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { getVideoDetail, type VideoDetail } from "@/lib/api/videos";
import { ApiError } from "@/lib/api/errors";
import { useSession } from "@/lib/hooks/use-session";

type VideoDetailState = {
  video: VideoDetail | null;
  isLoading: boolean;
  error: ApiError | null;
  refetch: () => Promise<void>;
};

export function useVideoDetail(videoId: string): VideoDetailState {
  const { session, isLoading: sessionLoading } = useSession();
  const [video, setVideo] = useState<VideoDetail | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<ApiError | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const accessToken = session?.access_token ?? null;

  // refetch 는 스켈레톤을 띄우지 않는 백그라운드 갱신. 첫 로드/영상 변경 때만
  // 아래 effect 가 isLoading=true 로 스켈레톤을 띄운다 (완료 시점 refetch 가
  // 화면 전체를 스켈레톤으로 깜빡여 iframe 을 리로드시키는 것 방지).
  const fetchDetail = useCallback(async (): Promise<void> => {
    if (!accessToken) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setError(null);
    try {
      const data = await getVideoDetail(accessToken, videoId, controller.signal);
      if (controller.signal.aborted) return;
      setVideo(data);
    } catch (err: unknown) {
      // abort 는 의도된 취소 → 조용히 무시 (silent 금지 위반 아님)
      if (controller.signal.aborted) return;
      if (err instanceof ApiError) {
        setError(err);
      } else {
        throw err;
      }
    } finally {
      if (!controller.signal.aborted) setIsLoading(false);
    }
  }, [accessToken, videoId]);

  useEffect(() => {
    if (sessionLoading) return;
    if (!accessToken) {
      // 세션 확정 + 토큰 없음 → 미인증 안전망 (layout 에서 redirect 되었어야 함)
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setVideo(null);
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    setVideo(null);
    void fetchDetail();

    return () => {
      abortRef.current?.abort();
    };
  }, [sessionLoading, accessToken, fetchDetail]);

  return { video, isLoading, error, refetch: fetchDetail };
}

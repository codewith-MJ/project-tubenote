"use client";

import { useEffect, useState } from "react";

import { getVideoDetail, type VideoDetail } from "@/lib/api/videos";
import { ApiError } from "@/lib/api/errors";
import { useSession } from "@/lib/hooks/use-session";

type VideoDetailState = {
  video: VideoDetail | null;
  isLoading: boolean;
  error: ApiError | null;
};

export function useVideoDetail(videoId: string): VideoDetailState {
  const { session, isLoading: sessionLoading } = useSession();
  const [video, setVideo] = useState<VideoDetail | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<ApiError | null>(null);

  const accessToken = session?.access_token ?? null;

  useEffect(() => {
    if (sessionLoading) return;
    if (!accessToken) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setVideo(null);
      setIsLoading(false);
      return;
    }

    let active = true;
    setIsLoading(true);
    setError(null);
    setVideo(null);

    getVideoDetail(accessToken, videoId)
      .then((data) => {
        if (!active) return;
        setVideo(data);
        setIsLoading(false);
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError) {
          setError(err);
          setIsLoading(false);
        } else {
          throw err;
        }
      });

    return () => {
      active = false;
    };
  }, [sessionLoading, accessToken, videoId]);

  return { video, isLoading, error };
}

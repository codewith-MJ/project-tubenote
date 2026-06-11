"use client";

import { useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Loader2 } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useRef } from "react";

import { AskPanel } from "@/components/ask-panel";
import { ChapterList } from "@/components/chapter-list";
import { IndexingProgress } from "@/components/indexing-progress";
import { Badge } from "@/components/ui/badge";
import {
  YoutubePlayer,
  type YoutubePlayerHandle,
} from "@/components/youtube-player";
import { Skeleton } from "@/components/ui/skeleton";
import { mapApiError } from "@/lib/api/error-messages";
import type { VideoDetail } from "@/lib/api/videos";
import { formatDuration } from "@/lib/format";
import {
  useJobProgress,
  type JobProgressState,
} from "@/lib/hooks/use-job-progress";
import { LIBRARY_QUERY_KEY } from "@/lib/hooks/use-library";
import {
  useVideoDetail,
  videoDetailQueryKey,
} from "@/lib/hooks/use-video-detail";

export default function VideoDetailPage() {
  const params = useParams<{ id: string }>();
  const videoId = params?.id ?? "";
  const queryClient = useQueryClient();
  const { video, isLoading, error } = useVideoDetail(videoId);
  // citation 칩 클릭 시 플레이어를 해당 초로 점프시킨다(명령형 ref 호출).
  const playerRef = useRef<YoutubePlayerHandle>(null);
  const handleSeek = useCallback((sec: number) => {
    playerRef.current?.seekTo(sec);
  }, []);
  // SSE 완료/연결오류 시 상세와 라이브러리 캐시를 무효화한다. 상세는 목차·상태를
  // 다시 가져오고, 라이브러리는 사이드바의 "준비 중" 배지를 완료 상태로 갱신한다.
  // useCallback으로 참조를 고정한다 — useJobProgress의 구독 effect가 onCompleted를
  // 의존성으로 가져, 매 렌더 새 함수면 인덱싱 중 SSE를 끊고 다시 여는 재연결이 반복된다.
  const handleCompleted = useCallback(() => {
    queryClient.invalidateQueries({ queryKey: videoDetailQueryKey(videoId) });
    queryClient.invalidateQueries({ queryKey: LIBRARY_QUERY_KEY });
  }, [queryClient, videoId]);
  const progress = useJobProgress(video?.job ?? null, {
    onCompleted: handleCompleted,
  });

  return (
    <section className="mx-auto w-full max-w-5xl px-4 py-6 sm:px-6">
      {isLoading && <DetailSkeleton />}

      {!isLoading && error?.errorCode === "video_not_found" && (
        <div className="flex flex-col items-center gap-3 py-16 text-center">
          <p className="text-lg font-semibold">노트를 찾을 수 없어요</p>
          <Link
            href="/"
            className="text-brand-red text-sm underline-offset-4 hover:underline"
          >
            홈으로 돌아가기
          </Link>
        </div>
      )}

      {!isLoading && error && error.errorCode !== "video_not_found" && (
        <p role="alert" className="text-destructive py-16 text-center text-sm">
          {mapApiError(error).message}
        </p>
      )}

      {!isLoading && !error && video && (
        <div className="grid gap-6 lg:grid-cols-[1.6fr_1fr]">
          <div className="flex flex-col gap-6">
            <YoutubePlayer
              ref={playerRef}
              videoId={video.video_id}
              title={video.title}
            />

            <div className="space-y-2">
              <h1 className="text-xl font-bold tracking-tight sm:text-2xl">
                {video.title}
              </h1>
              <div className="text-muted-foreground flex items-center gap-2 text-sm">
                <span>{formatDuration(video.duration_sec)}</span>
                {video.indexed_at === null && (
                  <Badge
                    variant="outline"
                    className="gap-1 border-amber-300 bg-amber-50 text-[10px] text-amber-700 dark:border-amber-700/40 dark:bg-amber-950/40 dark:text-amber-400"
                  >
                    <Loader2
                      className="size-2.5 animate-spin"
                      aria-hidden="true"
                    />
                    준비 중
                  </Badge>
                )}
              </div>
            </div>

            <ChapterSection video={video} progress={progress} />
          </div>

          <div className="h-[28rem] lg:sticky lg:top-20 lg:h-[calc(100vh-6.5rem)] lg:self-start">
            <AskPanel
              key={video.video_id}
              videoId={video.video_id}
              ready={video.indexed_at !== null}
              onSeek={handleSeek}
            />
          </div>
        </div>
      )}
    </section>
  );
}

function ChapterSection({
  video,
  progress,
}: {
  video: VideoDetail;
  progress: JobProgressState;
}) {
  const { job, chapters } = video;

  if (progress.failed || job?.status === "failed") {
    return (
      <div
        role="alert"
        className="border-destructive/30 bg-destructive/5 text-destructive flex items-start gap-3 rounded-lg border p-4 text-sm"
      >
        <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <p>
          {progress.errorMessage ??
            job?.error?.message ??
            "영상 분석에 실패했어요. 잠시 후 다시 시도해주세요."}
        </p>
      </div>
    );
  }

  if (chapters.length > 0 || job?.status === "completed") {
    return <ChapterList chapters={chapters} />;
  }

  // liveStage(SSE 실시간) 우선, 없으면 job 초기 스냅샷
  const live = progress.liveStage;
  return (
    <IndexingProgress
      stage={live?.stage ?? job?.stage ?? "pending"}
      stageIndex={live?.stageIndex ?? job?.stage_index ?? 0}
      totalStages={live?.totalStages ?? job?.total_stages ?? 0}
    />
  );
}

function DetailSkeleton() {
  return (
    <div className="flex flex-col gap-6" aria-label="로딩 중">
      <Skeleton className="aspect-video w-full rounded-lg" />
      <div className="space-y-2">
        <Skeleton className="h-7 w-3/4" />
        <Skeleton className="h-4 w-32" />
      </div>
      <Skeleton className="h-20 w-full rounded-lg" />
      <Skeleton className="h-20 w-full rounded-lg" />
    </div>
  );
}

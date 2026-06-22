"use client";

import { useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, Loader2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import type { GroupImperativeHandle, Layout } from "react-resizable-panels";

import { AskPanel } from "@/components/ask-panel";
import { ChapterList } from "@/components/chapter-list";
import { ErrorPage } from "@/components/error-page";
import { IndexingProgress } from "@/components/indexing-progress";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  ResizableHandle,
  ResizablePanel,
  ResizablePanelGroup,
} from "@/components/ui/resizable";
import {
  YoutubePlayer,
  type YoutubePlayerHandle,
} from "@/components/youtube-player";
import { Skeleton } from "@/components/ui/skeleton";
import { mapApiError, messageForJobError } from "@/lib/api/error-messages";
import type { VideoDetail } from "@/lib/api/videos";
import { formatDuration } from "@/lib/format";
import {
  useJobProgress,
  type JobProgressState,
} from "@/lib/hooks/use-job-progress";
import { LIBRARY_QUERY_KEY } from "@/lib/hooks/use-library";
import { useMediaQuery } from "@/lib/hooks/use-media-query";
import {
  useVideoDetail,
  videoDetailQueryKey,
} from "@/lib/hooks/use-video-detail";
import { createClient } from "@/lib/supabase/client";

// 이 폭 이상이면 영상·질문을 좌우로(가로 분할), 미만이면 위아래로(세로 분할) 둔다.
// Tailwind lg 브레이크포인트와 동일.
const WIDE_SCREEN_QUERY = "(min-width: 1024px)";
// 사용자가 드래그로 정한 분할 비율을 저장하는 localStorage 키.
const SPLIT_STORAGE_KEY = "video-detail-split";
// 목차는 chapter_split(2단계)에서 생성된다. 그 다음 단계(3단계~)에 들어서면 목차가
// DB 에 있으므로, 완료를 기다리지 않고 상세를 다시 불러 목차를 미리 띄운다.
const CHAPTERS_READY_STAGE_INDEX = 3;

export default function VideoDetailPage() {
  const params = useParams<{ id: string }>();
  const videoId = params?.id ?? "";
  const router = useRouter();
  const queryClient = useQueryClient();
  const { video, isLoading, error, refetch } = useVideoDetail(videoId);
  const isWide = useMediaQuery(WIDE_SCREEN_QUERY);

  // 이번 세션에서 인덱싱이 막 끝났는지. 완료 직후에만 "준비 완료" 칩을 잠깐 띄우고,
  // 새로고침(remount)·재방문하면 false 로 시작해 사라진다 — 완료된 영상에 영구 배지를
  // 달아 어수선해지는 걸 피하면서, 끝난 순간은 분명히 알린다.
  const [justCompleted, setJustCompleted] = useState(false);
  // 영상이 바뀌면 직전 영상의 "막 완료" 표시가 새 영상으로 새지 않게 리셋한다
  // (prop 변경 시 렌더 중 state 조정 — useAsk 와 동일 패턴, effect+setState 회피).
  const [trackedVideoId, setTrackedVideoId] = useState(videoId);
  if (videoId !== trackedVideoId) {
    setTrackedVideoId(videoId);
    setJustCompleted(false);
  }

  // 토큰 만료(401 auth_required)는 에러 화면 대신 자동 로그아웃 후 로그인으로 보낸다
  // (register-form 과 동일 패턴). 별도 화면을 만들지 않는다.
  const isAuthExpired = error?.errorCode === "auth_required";
  useEffect(() => {
    if (!isAuthExpired) return;
    void (async () => {
      await createClient().auth.signOut();
      router.replace("/login");
    })();
  }, [isAuthExpired, router]);
  // citation 칩 클릭 시 플레이어를 해당 초로 점프시킨다(명령형 ref 호출).
  const playerRef = useRef<YoutubePlayerHandle>(null);
  const handleSeek = useCallback((sec: number) => {
    playerRef.current?.seekTo(sec);
  }, []);

  // 분할 비율 영속화: 저장된 레이아웃을 mount 후 복원하고(SSR/hydration 은 기본 비율로
  // 일치시켜 둠), 드래그로 바뀔 때마다 저장한다.
  const splitRef = useRef<GroupImperativeHandle>(null);
  useEffect(() => {
    const saved = window.localStorage.getItem(SPLIT_STORAGE_KEY);
    if (saved === null) return;
    try {
      splitRef.current?.setLayout(JSON.parse(saved) as Layout);
    } catch (err) {
      console.warn("저장된 분할 레이아웃을 복원하지 못했습니다", err);
    }
  }, []);
  const handleLayoutChanged = useCallback((layout: Layout) => {
    window.localStorage.setItem(SPLIT_STORAGE_KEY, JSON.stringify(layout));
  }, []);
  // SSE 완료/연결오류 시 상세와 라이브러리 캐시를 무효화한다. 상세는 목차·상태를
  // 다시 가져오고, 라이브러리는 사이드바의 "준비 중" 배지를 완료 상태로 갱신한다.
  // useCallback으로 참조를 고정한다 — useJobProgress의 구독 effect가 onCompleted를
  // 의존성으로 가져, 매 렌더 새 함수면 인덱싱 중 SSE를 끊고 다시 여는 재연결이 반복된다.
  const handleCompleted = useCallback(() => {
    setJustCompleted(true);
    queryClient.invalidateQueries({ queryKey: videoDetailQueryKey(videoId) });
    queryClient.invalidateQueries({ queryKey: LIBRARY_QUERY_KEY });
  }, [queryClient, videoId]);
  // 실패 시엔 라이브러리 캐시만 무효화한다(사이드바 status 갱신용). 상세 화면의
  // 실패 표시는 useJobProgress 의 라이브 state(progress.failed/errorMessage)가 이미
  // 담당하므로 detail refetch 는 불필요. handleCompleted 와 같은 사유로 참조를 고정한다.
  const handleFailed = useCallback(() => {
    queryClient.invalidateQueries({ queryKey: LIBRARY_QUERY_KEY });
  }, [queryClient]);
  const progress = useJobProgress(video?.job ?? null, {
    onCompleted: handleCompleted,
    onFailed: handleFailed,
  });

  // 이미 실패한 job 으로 상세에 진입하면 SSE 를 재구독하지 않아(진행 중 job 만 구독)
  // onFailed 가 안 불려 사이드바가 "준비 중"으로 stale 하게 남는다. 진입 시 한 번
  // 라이브러리를 무효화해 사이드바 배지를 "실패"로 맞춘다(라이브 실패 경로는 onFailed 가 담당).
  const jobFailed = video?.job?.status === "failed";
  useEffect(() => {
    if (jobFailed) {
      queryClient.invalidateQueries({ queryKey: LIBRARY_QUERY_KEY });
    }
  }, [jobFailed, queryClient]);

  // 목차 생성 단계가 지나면 상세를 한 번 다시 불러 목차를 미리 띄운다(완료 invalidate 까지
  // 기다리면 목차가 끝에야 보인다). 목차가 들어오면 hasChapters 가 참이 돼 멈춘다.
  const liveStageIndex = progress.liveStage?.stageIndex ?? 0;
  const hasChapters = (video?.chapters.length ?? 0) > 0;
  useEffect(() => {
    if (liveStageIndex >= CHAPTERS_READY_STAGE_INDEX && !hasChapters) {
      queryClient.invalidateQueries({ queryKey: videoDetailQueryKey(videoId) });
    }
  }, [liveStageIndex, hasChapters, queryClient, videoId]);

  // 콘텐츠/데이터 에러는 헤더·사이드바가 살아 있는 셸 안에서 보여 준다(다른 노트·홈으로
  // 바로 이동할 수 있게). 셸을 비우는 전체화면은 루트 error/404 의 몫이다.
  if (isLoading) {
    return (
      <section className="mx-auto w-full max-w-5xl px-4 py-6 sm:px-6">
        <DetailSkeleton />
      </section>
    );
  }

  if (error?.errorCode === "video_not_found") {
    return (
      <ErrorPage
        title="노트를 찾을 수 없어요"
        description="이미 삭제되었거나 잘못된 주소예요."
      >
        <Button
          size="lg"
          variant="outline"
          className="h-11 w-full"
          render={<Link href="/" />}
        >
          홈으로
        </Button>
      </ErrorPage>
    );
  }

  // 토큰 만료는 위 effect 가 로그인으로 보내는 중 — 깜빡이는 에러 화면 대신 비워 둔다.
  if (isAuthExpired) {
    return null;
  }

  if (error) {
    return (
      <ErrorPage
        title="노트를 불러오지 못했어요"
        description={mapApiError(error).message}
      >
        <Button size="lg" className="h-11 w-full" onClick={() => refetch()}>
          다시 시도
        </Button>
        <Button
          size="lg"
          variant="outline"
          className="h-11 w-full"
          render={<Link href="/" />}
        >
          홈으로
        </Button>
      </ErrorPage>
    );
  }

  if (!video) {
    return null;
  }

  return (
    <section className="mx-auto w-full max-w-5xl px-4 py-6 sm:px-6">
      <div className="h-[calc(100dvh-6.5rem)]">
          <ResizablePanelGroup
            // 넓은 화면은 좌우, 좁은 화면은 위아래로 분할. 경계는 드래그로 조절되고
            // 바뀐 비율은 handleLayoutChanged 가 localStorage 에 저장한다.
            orientation={isWide ? "horizontal" : "vertical"}
            id="video-detail-split"
            groupRef={splitRef}
            onLayoutChanged={handleLayoutChanged}
          >
            <ResizablePanel
              id="main"
              defaultSize="62%"
              minSize="40%"
              className="min-h-0"
            >
              <div className="flex h-full flex-col gap-6 overflow-y-auto pr-3">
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
                    <DetailStatusBadge
                      video={video}
                      progress={progress}
                      justCompleted={justCompleted}
                    />
                  </div>
                </div>

                <ChapterSection video={video} progress={progress} />
              </div>
            </ResizablePanel>

            <ResizableHandle withHandle />

            <ResizablePanel
              id="ask"
              defaultSize="38%"
              minSize="25%"
              className="min-h-0"
            >
              <div className="h-full pt-3 pl-0 lg:pt-0 lg:pl-3">
                <AskPanel
                  key={video.video_id}
                  videoId={video.video_id}
                  ready={video.indexed_at !== null}
                  onSeek={handleSeek}
                />
              </div>
            </ResizablePanel>
          </ResizablePanelGroup>
        </div>
    </section>
  );
}

// 제목 옆 상태 칩. 실패면 "실패", 완료(indexed_at)면 — 이번 세션에서 막 끝났을 때만 "준비 완료"를
// 잠깐 보여 주고 재방문·새로고침 시엔 칩 없음 —, 그 외 미완료는 "준비 중".
// 실패 판정은 ChapterSection 과 동일(live progress 또는 job 스냅샷).
function DetailStatusBadge({
  video,
  progress,
  justCompleted,
}: {
  video: VideoDetail;
  progress: JobProgressState;
  justCompleted: boolean;
}) {
  if (progress.failed || video.job?.status === "failed") {
    return (
      <Badge variant="destructive" className="gap-1 text-[10px]">
        <AlertCircle className="size-2.5" aria-hidden="true" />
        실패
      </Badge>
    );
  }

  if (video.indexed_at !== null) {
    if (!justCompleted) return null;
    return (
      <Badge
        variant="outline"
        className="gap-1 border-green-300 bg-green-50 text-[10px] text-green-700 dark:border-green-700/40 dark:bg-green-950/40 dark:text-green-400"
      >
        <CheckCircle2 className="size-2.5" aria-hidden="true" />
        준비 완료
      </Badge>
    );
  }

  return (
    <Badge
      variant="outline"
      className="gap-1 border-amber-300 bg-amber-50 text-[10px] text-amber-700 dark:border-amber-700/40 dark:bg-amber-950/40 dark:text-amber-400"
    >
      <Loader2 className="size-2.5 animate-spin" aria-hidden="true" />
      준비 중
    </Badge>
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
          {/* SSE 활성 중엔 progress.errorMessage(한국어), 재방문 시엔 재구독을 안 해
              null 이므로 job.error.error_code 를 한국어로 매핑한다(영어 원문 비노출). */}
          {progress.errorMessage ??
            (job?.error ? messageForJobError(job.error.error_code) : null) ??
            "영상 분석에 실패했어요. 잠시 후 다시 시도해주세요."}
        </p>
      </div>
    );
  }

  // 목차는 파이프라인 중간(chapter_split)에서 생성되고 이후 임베딩·적재 단계가 남는다.
  // 따라서 "목차 존재"가 아니라 indexed_at/job 완료를 진짜 완료 신호로 본다 —
  // 목차가 떠도 완료 전까지 진행 표시를 유지해 "분석 중"임을 알린다.
  const isComplete = video.indexed_at !== null || job?.status === "completed";
  const live = progress.liveStage; // SSE 실시간 우선, 없으면 job 초기 스냅샷

  return (
    <div className="flex flex-col gap-6">
      {/* 진행 표시(분석 중)를 위에, 지금까지 생성된 목차를 아래에 둔다. */}
      {!isComplete && (
        <IndexingProgress
          stage={live?.stage ?? job?.stage ?? "pending"}
          stageIndex={live?.stageIndex ?? job?.stage_index ?? 0}
          totalStages={live?.totalStages ?? job?.total_stages ?? 0}
        />
      )}
      {(chapters.length > 0 || isComplete) && (
        <ChapterList chapters={chapters} />
      )}
    </div>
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

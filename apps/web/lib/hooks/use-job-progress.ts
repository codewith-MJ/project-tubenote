"use client";

import { useEffect, useState } from "react";

import { messageForJobError } from "@/lib/api/error-messages";
import {
  streamJobProgress,
  type JobErrorEvent,
  type StageEvent,
} from "@/lib/api/job-stream";
import type { JobInfo, JobStatus } from "@/lib/api/videos";
import { useSession } from "@/lib/hooks/use-session";

export type LiveStage = {
  stage: string;
  stageIndex: number;
  totalStages: number;
};

export type JobProgressState = {
  liveStage: LiveStage | null;
  failed: boolean;
  errorMessage: string | null;
};

type JobProgressOptions = {
  onCompleted: () => void;
  // job 실패 시 호출(라이브러리 캐시 무효화 등). 무효화 책임은 호출측에 두어
  // 훅이 queryClient 에 의존하지 않게 한다.
  onFailed?: () => void;
};

function isActive(status: JobStatus | undefined): boolean {
  return status === "pending" || status === "running";
}

// SSE 로 job 진행을 구독한다. pending/running 인 job 만 구독하고,
// completed → onCompleted(refetch) 호출 후 종료, error → 로컬 실패 상태.
export function useJobProgress(
  job: JobInfo | null,
  { onCompleted, onFailed }: JobProgressOptions,
): JobProgressState {
  const { session } = useSession();
  const accessToken = session?.access_token ?? null;
  const jobId = job?.job_id ?? null;

  const [liveStage, setLiveStage] = useState<LiveStage | null>(null);
  const [failed, setFailed] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // job 이 바뀌면(다른 영상/재시도) 이전 job 의 잔여 진행 상태를 비운다.
  // React 권장 패턴: prop 변경 시 렌더 중 state 조정 (effect+setState 회피)
  const [trackedJobId, setTrackedJobId] = useState<string | null>(jobId);
  if (jobId !== trackedJobId) {
    setTrackedJobId(jobId);
    setLiveStage(null);
    setFailed(false);
    setErrorMessage(null);
  }

  const shouldSubscribe =
    isActive(job?.status) && jobId !== null && accessToken !== null;

  useEffect(() => {
    if (!shouldSubscribe || jobId === null || accessToken === null) return;

    const controller = new AbortController();
    streamJobProgress(
      accessToken,
      jobId,
      {
        onStage: (event: StageEvent) =>
          setLiveStage({
            stage: event.stage,
            stageIndex: event.stage_index,
            totalStages: event.total_stages,
          }),
        onCompleted: () => {
          controller.abort();
          onCompleted();
        },
        onError: (event: JobErrorEvent) => {
          controller.abort();
          setFailed(true);
          // 백엔드 원문(영어 가능)이 아니라 error_code 로 한국어 안내를 도출한다.
          setErrorMessage(messageForJobError(event.error_code));
          onFailed?.();
        },
      },
      controller.signal,
    ).catch(() => {
      // abort 는 의도된 취소 → 무시. 그 외 연결 에러는 refetch 1회로 상태
      // 동기화 (refetch 가 영속 에러면 detail 쪽에서 표면화, 지수 백오프
      // 재연결은 #11 소관)
      if (controller.signal.aborted) return;
      onCompleted();
    });

    return () => {
      controller.abort();
    };
  }, [shouldSubscribe, jobId, accessToken, onCompleted, onFailed]);

  return { liveStage, failed, errorMessage };
}

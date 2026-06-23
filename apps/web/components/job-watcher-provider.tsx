"use client";

import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { streamJobProgress } from "@/lib/api/job-stream";
import { useLibraryContext } from "@/lib/hooks/library-context";
import { LIBRARY_QUERY_KEY } from "@/lib/hooks/use-library";
import { useSession } from "@/lib/hooks/use-session";
import { videoDetailQueryKey } from "@/lib/hooks/use-video-detail";

// 브라우저 HTTP/1.1 동시 연결 한계를 고려한 방어적 상한. 실사용은 1~2개 가정.
const MAX_CONCURRENT = 6;

type JobWatcherValue = {
  // 이번 세션에서 방금 완료된 영상의 video_id 집합. 사이드바 "준비 완료" 배지(U4)가
  // 읽는다. 메모리 only — 새로고침하면 사라진다.
  justCompletedIds: Set<string>;
};

const JobWatcherContext = createContext<JobWatcherValue | null>(null);

// 현재 경로가 영상 상세(`/videos/{id}`)면 그 video_id, 아니면 null. (app-sidebar 와 동일 패턴)
function currentPathVideoId(pathname: string | null): string | null {
  if (pathname === null || !pathname.startsWith("/videos/")) return null;
  return pathname.split("/")[2] ?? null;
}

type Subscription = { controller: AbortController; jobId: string };

// 진행 중 항목을 앱 전역에서 구독해, 완료/실패 순간 어느 화면에 있든 목록 캐시를
// 무효화하고(사이드바 status 갱신) 완료 영상을 기록한다. 상세 페이지의 useJobProgress
// 는 단계 표시용으로 그대로 두고, 워처는 완료 부수효과만 담당한다(백엔드 broker 는
// 한 job 다중 구독 허용).
export function JobWatcherProvider({ children }: { children: React.ReactNode }) {
  const { session } = useSession();
  const accessToken = session?.access_token ?? null;
  const { items } = useLibraryContext();
  const queryClient = useQueryClient();
  const router = useRouter();
  const pathname = usePathname();
  // 완료 콜백은 deps 가 [items, accessToken, queryClient, router] 인 effect 안의 클로저라,
  // 화면만 이동(pathname 변경)했을 때는 재실행되지 않는다. 그래서 pathname 은 그 deps 에서
  // 빼고 별도 effect 로 ref 에 동기화해 두었다가, 완료 시점에 최신 경로를 읽어 "지금 보고
  // 있는 영상이면 토스트 생략"을 정확히 판정한다.
  const pathnameRef = useRef<string | null>(pathname);
  useEffect(() => {
    pathnameRef.current = pathname;
  }, [pathname]);

  const [justCompletedIds, setJustCompletedIds] = useState<Set<string>>(
    () => new Set(),
  );
  // video_id → 현재 열린 구독. 렌더와 무관한 가변 풀이라 ref.
  const subscriptionsRef = useRef<Map<string, Subscription>>(new Map());
  // 터미널(완료/실패) 이벤트를 이미 받은 job_id. 이걸로 가드해야 완료 직후 목록이
  // 잠깐 stale(같은 job_id 로 여전히 indexing)이어도 그 job 을 다시 구독→즉시 터미널
  // →부수효과 재발생하는 replay 를 차단한다. job_id 기준이라 실패 후 재인덱싱의
  // 새 job_id 는 자연히 통과한다.
  const terminalJobsRef = useRef<Set<string>>(new Set());

  // 구독 풀 갱신: items/토큰 변화에 맞춰 점진 조정. cleanup 없음(매 변경마다 풀을
  // 헐었다 다시 짓지 않도록) — 진짜 정리는 아래 언마운트 이펙트가 담당.
  useEffect(() => {
    const subs = subscriptionsRef.current;

    // 토큰 없음(로그아웃/세션 소실): 전체 정리 + 세션 메모리(완료 집합·터미널 기록)도
    // 비운다(다음 사용자에게 옛 video_id 가 새어 엉뚱한 배지 뜨는 것 방지).
    if (accessToken === null) {
      for (const sub of subs.values()) sub.controller.abort();
      subs.clear();
      terminalJobsRef.current.clear();
      // 인증(외부 시스템)이 사라진 데 맞춰 세션 상태를 비우는 정당한 동기화라 effect 안의
      // setState 가 맞다. 이미 비어 있으면 같은 참조를 돌려 재렌더도 막는다.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setJustCompletedIds((prev) => (prev.size === 0 ? prev : new Set()));
      return;
    }

    const invalidateLibrary = (): void => {
      // prefix 매칭이라 ["library", userId] 도 함께 무효화된다.
      void queryClient.invalidateQueries({ queryKey: LIBRARY_QUERY_KEY });
    };

    const handleTerminal = (
      videoId: string,
      jobId: string,
      kind: "completed" | "error",
    ): void => {
      subs.get(videoId)?.controller.abort();
      subs.delete(videoId);
      terminalJobsRef.current.add(jobId);
      invalidateLibrary();
      void queryClient.invalidateQueries({
        queryKey: videoDetailQueryKey(videoId),
      });
      if (kind === "completed") {
        setJustCompletedIds((prev) => {
          const next = new Set(prev);
          next.add(videoId);
          return next;
        });
        // 지금 그 영상 상세를 보고 있으면 토스트 생략 — 상세 페이지가 자체 "준비 완료"
        // 칩을 띄우므로 중복. 현재 경로는 ref 로 최신값을 읽는다(위 동기화 참고).
        if (currentPathVideoId(pathnameRef.current) !== videoId) {
          notifyCompleted(videoId);
        }
      }
      // 실패는 토스트도 배지도 없음 — 무효화로 사이드바 status 가 failed 로 바뀌는 것까지만.
    };

    const notifyCompleted = (videoId: string): void => {
      const id = toast.success(
        <button
          type="button"
          onClick={() => {
            router.push(`/videos/${videoId}`);
            toast.dismiss(id);
          }}
          className="flex w-full flex-col gap-1 text-left"
        >
          <p className="text-sm font-semibold leading-tight">
            노트가 준비됐어요
          </p>
          <p className="text-muted-foreground text-xs leading-relaxed">
            영상 내용을 지금 바로 물어볼 수 있어요.
          </p>
        </button>,
      );
    };

    // 우리 abort 도 터미널 이벤트도 아닌 종료(연결 끊김). 토스트 없이 목록만
    // 재동기화하고, 다음 목록 갱신에서 (여전히 indexing 이면) 이 이펙트가 재구독한다.
    // 즉시 재구독 루프는 만들지 않는다(useJobProgress 의 drop→refetch 와 동형).
    const handleDrop = (videoId: string): void => {
      subs.delete(videoId);
      invalidateLibrary();
    };

    const subscribe = (videoId: string, jobId: string): void => {
      if (subs.size >= MAX_CONCURRENT) {
        // 사일런트 캡 금지 — 드롭을 로그로 남긴다.
        console.warn(
          `[JobWatcher] 동시 구독 상한(${MAX_CONCURRENT}) 초과 — ${videoId} 구독 건너뜀`,
        );
        return;
      }
      const controller = new AbortController();
      subs.set(videoId, { controller, jobId });
      streamJobProgress(
        accessToken,
        jobId,
        {
          onStage: () => {}, // 전역 워처는 단계 표시를 하지 않는다(상세 useJobProgress 담당).
          onCompleted: () => handleTerminal(videoId, jobId, "completed"),
          onError: () => handleTerminal(videoId, jobId, "error"),
        },
        controller.signal,
      )
        .then(() => {
          if (!controller.signal.aborted) handleDrop(videoId);
        })
        .catch(() => {
          if (!controller.signal.aborted) handleDrop(videoId);
        });
    };

    const indexing = items.filter(
      (i) => i.status === "indexing" && i.job_id !== null,
    );
    const indexingIds = new Set(indexing.map((i) => i.video_id));

    // 더 이상 진행 중이 아닌 기존 구독 정리.
    for (const [videoId, sub] of subs) {
      if (!indexingIds.has(videoId)) {
        sub.controller.abort();
        subs.delete(videoId);
      }
    }

    // 신규/변경 구독.
    for (const item of indexing) {
      const jobId = item.job_id as string;
      const existing = subs.get(item.video_id);
      if (existing) {
        if (existing.jobId === jobId) continue; // 이미 같은 job 구독 중
        // 구독을 연 채로 job_id 가 바뀜(재인덱싱 진행 중) → 옛 구독 정리 후 새 job 구독.
        existing.controller.abort();
        subs.delete(item.video_id);
      }
      if (terminalJobsRef.current.has(jobId)) continue; // 이미 끝난 job 재구독 방지
      subscribe(item.video_id, jobId);
    }
  }, [items, accessToken, queryClient, router]);

  // 언마운트 시에만 전체 구독 정리.
  useEffect(() => {
    const subs = subscriptionsRef.current;
    return () => {
      for (const sub of subs.values()) sub.controller.abort();
      subs.clear();
    };
  }, []);

  const value = useMemo<JobWatcherValue>(
    () => ({ justCompletedIds }),
    [justCompletedIds],
  );

  return (
    <JobWatcherContext.Provider value={value}>
      {children}
    </JobWatcherContext.Provider>
  );
}

export function useJobWatcher(): JobWatcherValue {
  const ctx = useContext(JobWatcherContext);
  if (!ctx) {
    throw new Error("useJobWatcher는 JobWatcherProvider 안에서만 사용 가능");
  }
  return ctx;
}

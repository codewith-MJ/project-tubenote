import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import VideoDetailPage from "@/app/(authed)/videos/[id]/page";
import { ApiError } from "@/lib/api/errors";
import type { JobInfo, VideoDetail } from "@/lib/api/videos";

vi.mock("next/link", () => ({
  default: ({
    children,
    href,
  }: {
    children: React.ReactNode;
    href: string;
  }) => <a href={href}>{children}</a>,
}));

const { routerReplaceMock, signOutMock } = vi.hoisted(() => ({
  routerReplaceMock: vi.fn(),
  signOutMock: vi.fn(),
}));
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "abc" }),
  useRouter: () => ({ replace: routerReplaceMock }),
}));

vi.mock("@/lib/supabase/client", () => ({
  createClient: () => ({ auth: { signOut: signOutMock } }),
}));

const { invalidateQueriesMock } = vi.hoisted(() => ({
  invalidateQueriesMock: vi.fn(),
}));
vi.mock("@tanstack/react-query", () => ({
  useQueryClient: () => ({ invalidateQueries: invalidateQueriesMock }),
}));

const useVideoDetailMock = vi.fn();
vi.mock("@/lib/hooks/use-video-detail", () => ({
  useVideoDetail: () => useVideoDetailMock(),
  videoDetailQueryKey: (videoId: string) => ["video-detail", videoId],
}));

const useJobProgressMock = vi.fn();
vi.mock("@/lib/hooks/use-job-progress", () => ({
  useJobProgress: (
    job: JobInfo | null,
    opts: { onCompleted: () => void },
  ) => useJobProgressMock(job, opts),
}));

// 플레이어·패널은 각자 단위(F5/F4)에서 검증됨. 페이지 테스트는 배선만 본다 —
// 어떤 props 로 호출되는지, citation 클릭(onSeek)이 플레이어 seekTo 로 위임되는지.
const { seekToMock } = vi.hoisted(() => ({ seekToMock: vi.fn() }));
const youtubePlayerPropsMock = vi.fn();
vi.mock("@/components/youtube-player", async () => {
  const { useImperativeHandle } = await import("react");
  return {
    YoutubePlayer: (props: {
      videoId: string;
      title: string;
      ref?: React.Ref<{ seekTo: (sec: number) => void }>;
    }) => {
      youtubePlayerPropsMock(props);
      useImperativeHandle(props.ref, () => ({ seekTo: seekToMock }), []);
      return <div data-testid="youtube-player" />;
    },
  };
});

const askPanelPropsMock = vi.fn();
vi.mock("@/components/ask-panel", () => ({
  AskPanel: (props: {
    videoId: string;
    ready: boolean;
    onSeek: (sec: number) => void;
  }) => {
    askPanelPropsMock(props);
    return (
      <button
        type="button"
        data-testid="ask-panel-seek"
        onClick={() => props.onSeek(130)}
      >
        ask-panel
      </button>
    );
  },
}));

// resizable 은 ResizeObserver 의존이라 jsdom 에서 패스스루로 대체(레이아웃 동작은 라이브러리 책임).
const panelGroupPropsMock = vi.fn();
vi.mock("@/components/ui/resizable", () => ({
  ResizablePanelGroup: ({
    children,
    orientation,
  }: {
    children: React.ReactNode;
    orientation: string;
  }) => {
    panelGroupPropsMock({ orientation });
    return <div data-testid="panel-group">{children}</div>;
  },
  ResizablePanel: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  ResizableHandle: () => <div data-testid="resize-handle" />,
}));

// 넓은 화면(가로 분할) 기준으로 고정.
vi.mock("@/lib/hooks/use-media-query", () => ({
  useMediaQuery: () => true,
}));

const idleProgress = { liveStage: null, failed: false, errorMessage: null };

const sample: VideoDetail = {
  video_id: "abc",
  title: "샘플 제목",
  duration_sec: 125,
  indexed_at: null,
  chapters: [],
  job: null,
};

function job(overrides: Partial<JobInfo>): JobInfo {
  return {
    job_id: "job-1",
    status: "running",
    stage: "chunking",
    stage_index: 2,
    total_stages: 3,
    error: null,
    ...overrides,
  };
}

// jsdom 의 localStorage 는 이 환경에서 불안정해 메모리 구현으로 대체한다
// (use-sidebar-state 테스트와 동일 패턴). 분할 비율 영속화가 이를 사용한다.
function installMemoryStorage() {
  const store = new Map<string, string>();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, String(v)),
      removeItem: (k: string) => void store.delete(k),
      clear: () => store.clear(),
      key: (i: number) => Array.from(store.keys())[i] ?? null,
      get length() {
        return store.size;
      },
    },
  });
}

beforeEach(() => {
  installMemoryStorage();
  useJobProgressMock.mockReturnValue(idleProgress);
});

afterEach(() => vi.clearAllMocks());

describe("VideoDetailPage", () => {
  it("로딩 중이면 스켈레톤 노출", () => {
    useVideoDetailMock.mockReturnValue({
      video: null,
      isLoading: true,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.getByLabelText("로딩 중")).toBeInTheDocument();
  });

  it("정상 시 플레이어·제목·메타·질문 패널 렌더", () => {
    useVideoDetailMock.mockReturnValue({
      video: sample,
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.getByText("샘플 제목")).toBeInTheDocument();
    expect(screen.getByText("2분 5초")).toBeInTheDocument();
    expect(screen.getByText("준비 중")).toBeInTheDocument();
    expect(youtubePlayerPropsMock).toHaveBeenCalledWith(
      expect.objectContaining({ videoId: "abc", title: "샘플 제목" }),
    );
    // 미인덱싱이므로 패널에 ready=false 전달.
    expect(askPanelPropsMock).toHaveBeenCalledWith(
      expect.objectContaining({ videoId: "abc", ready: false }),
    );
  });

  it("citation 클릭(onSeek) → 플레이어 seekTo 위임", () => {
    useVideoDetailMock.mockReturnValue({
      video: { ...sample, indexed_at: "2026-05-28" },
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    fireEvent.click(screen.getByTestId("ask-panel-seek"));
    expect(seekToMock).toHaveBeenCalledWith(130);
  });

  it("리사이즈 가능한 2단 레이아웃(패널 그룹 + 핸들) 렌더", () => {
    useVideoDetailMock.mockReturnValue({
      video: sample,
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.getByTestId("panel-group")).toBeInTheDocument();
    expect(screen.getByTestId("resize-handle")).toBeInTheDocument();
    // 넓은 화면이면 가로 분할.
    expect(panelGroupPropsMock).toHaveBeenCalledWith({
      orientation: "horizontal",
    });
  });

  it("indexed_at 값 있으면 '준비 중' 뱃지 미표시", () => {
    useVideoDetailMock.mockReturnValue({
      video: { ...sample, indexed_at: "2026-05-28" },
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.queryByText("준비 중")).not.toBeInTheDocument();
  });

  it("인덱싱 중에는 목차가 떠도 진행 바를 함께 노출", () => {
    // 목차는 중간 단계에서 생성되고 이후 단계가 남으므로, 완료 전까지 진행 표시 유지.
    useVideoDetailMock.mockReturnValue({
      video: {
        ...sample,
        chapters: [
          { chapter_index: 0, title: "도입부", start_sec: 0, end_sec: 30 },
          { chapter_index: 1, title: "본론", start_sec: 30, end_sec: 90 },
        ],
        job: job({ status: "running" }),
      },
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.getByText("목차")).toBeInTheDocument();
    expect(screen.getByText("도입부")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toBeInTheDocument();
  });

  it("목차 생성 단계가 지나고 목차가 비어 있으면 상세를 다시 불러옴", () => {
    useVideoDetailMock.mockReturnValue({
      video: { ...sample, chapters: [], job: job({ status: "running" }) },
      isLoading: false,
      error: null,
    });
    // 3단계(chunking)에 들어섰지만 클라이언트엔 아직 목차가 없음 → 재요청.
    useJobProgressMock.mockReturnValue({
      liveStage: { stage: "chunking", stageIndex: 3, totalStages: 6 },
      failed: false,
      errorMessage: null,
    });
    render(<VideoDetailPage />);
    expect(invalidateQueriesMock).toHaveBeenCalledWith({
      queryKey: ["video-detail", "abc"],
    });
  });

  it("완료되면(indexed_at) 목차만 노출하고 진행 바는 사라짐", () => {
    useVideoDetailMock.mockReturnValue({
      video: {
        ...sample,
        indexed_at: "2026-05-28",
        chapters: [
          { chapter_index: 0, title: "도입부", start_sec: 0, end_sec: 30 },
        ],
        job: job({ status: "completed" }),
      },
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.getByText("목차")).toBeInTheDocument();
    expect(screen.getByText("도입부")).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("chapters 없고 진행 중이면 진행 바 노출", () => {
    useVideoDetailMock.mockReturnValue({
      video: { ...sample, job: job({ status: "running", stage: "chunking" }) },
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.getByRole("progressbar")).toBeInTheDocument();
    expect(screen.getByText("내용을 정리하고 있어요")).toBeInTheDocument();
  });

  it("job 없으면 진행 바 폴백 노출", () => {
    useVideoDetailMock.mockReturnValue({
      video: sample,
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.getByRole("progressbar")).toBeInTheDocument();
  });

  it("job 실패면 인라인 에러(alert) 노출 — error_code 한국어 매핑(영어 원문 비노출)", () => {
    useVideoDetailMock.mockReturnValue({
      video: {
        ...sample,
        job: job({
          status: "failed",
          error: {
            error_code: "no_transcript",
            // 백엔드 영어 원문 — 새로고침 재방문 시 progress.errorMessage 가 null 이라
            // 이 message 가 그대로 노출되던 회귀를 막는다. error_code 로 한국어 매핑.
            message: "raw backend message",
            retryable: false,
          },
        }),
      },
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "이 영상에는 자막이 없어 노트를 만들 수 없어요. 음성 인식 지원은 준비 중이에요.",
    );
    expect(screen.queryByText("raw backend message")).not.toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("실패한 영상은 헤더 상태 칩이 '실패'(준비 중 아님)", () => {
    useVideoDetailMock.mockReturnValue({
      video: {
        ...sample,
        job: job({
          status: "failed",
          error: { error_code: "no_transcript", message: "x", retryable: false },
        }),
      },
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.getByText("실패")).toBeInTheDocument();
    expect(screen.queryByText("준비 중")).not.toBeInTheDocument();
  });

  it("진행 중 영상은 헤더 상태 칩이 '준비 중'", () => {
    useVideoDetailMock.mockReturnValue({
      video: { ...sample, job: job({ status: "running" }) },
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.getByText("준비 중")).toBeInTheDocument();
    expect(screen.queryByText("실패")).not.toBeInTheDocument();
  });

  it("실패한 영상 진입 시 라이브러리 캐시를 무효화(사이드바 '실패' 반영)", () => {
    useVideoDetailMock.mockReturnValue({
      video: {
        ...sample,
        job: job({
          status: "failed",
          error: { error_code: "no_transcript", message: "x", retryable: false },
        }),
      },
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(invalidateQueriesMock).toHaveBeenCalledWith({ queryKey: ["library"] });
  });

  it("completed인데 chapters 비면 목차 빈 안내 노출", () => {
    useVideoDetailMock.mockReturnValue({
      video: { ...sample, job: job({ status: "completed" }) },
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.getByText("아직 목차가 없어요.")).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("useJobProgress 에 video.job 을 넘기고 완료 시 상세·라이브러리 캐시를 무효화", () => {
    useVideoDetailMock.mockReturnValue({
      video: sample,
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(useJobProgressMock).toHaveBeenCalledWith(
      sample.job,
      expect.objectContaining({ onCompleted: expect.any(Function) }),
    );
    // onCompleted(SSE 완료/연결오류 콜백) 호출 → 상세·라이브러리 캐시 무효화
    const opts = useJobProgressMock.mock.calls[0][1] as {
      onCompleted: () => void;
    };
    // onCompleted 는 "준비 완료" state 도 켜므로 act 로 감싼다.
    act(() => opts.onCompleted());
    expect(invalidateQueriesMock).toHaveBeenCalledWith({
      queryKey: ["video-detail", "abc"],
    });
    expect(invalidateQueriesMock).toHaveBeenCalledWith({
      queryKey: ["library"],
    });
  });

  it("완료된 영상 재방문 시 헤더 칩 없음(완료 표시는 막 끝났을 때만)", () => {
    useVideoDetailMock.mockReturnValue({
      video: {
        ...sample,
        indexed_at: "2026-06-22T00:00:00Z",
        job: job({ status: "completed" }),
      },
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.queryByText("준비 완료")).not.toBeInTheDocument();
    expect(screen.queryByText("준비 중")).not.toBeInTheDocument();
    expect(screen.queryByText("실패")).not.toBeInTheDocument();
  });

  it("이번 세션에서 막 완료되면 '준비 완료' 칩 노출", () => {
    useVideoDetailMock.mockReturnValue({
      video: {
        ...sample,
        indexed_at: "2026-06-22T00:00:00Z",
        job: job({ status: "completed" }),
      },
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.queryByText("준비 완료")).not.toBeInTheDocument();
    const opts = useJobProgressMock.mock.calls[0][1] as {
      onCompleted: () => void;
    };
    act(() => opts.onCompleted());
    expect(screen.getByText("준비 완료")).toBeInTheDocument();
  });

  it("progress.failed 면 실시간 에러 메시지 노출 (job 진행 중이어도)", () => {
    useVideoDetailMock.mockReturnValue({
      video: { ...sample, job: job({ status: "running" }) },
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    });
    useJobProgressMock.mockReturnValue({
      liveStage: null,
      failed: true,
      errorMessage: "자막을 찾지 못했어요.",
    });
    render(<VideoDetailPage />);
    expect(screen.getByRole("alert")).toHaveTextContent("자막을 찾지 못했어요.");
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("liveStage 가 job 스냅샷보다 우선해 라벨 표시", () => {
    useVideoDetailMock.mockReturnValue({
      video: { ...sample, job: job({ stage: "chunking", stage_index: 2 }) },
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    });
    useJobProgressMock.mockReturnValue({
      liveStage: { stage: "transcript_fetch", stageIndex: 0, totalStages: 3 },
      failed: false,
      errorMessage: null,
    });
    render(<VideoDetailPage />);
    expect(screen.getByText("자막을 가져오고 있어요")).toBeInTheDocument();
  });

  it("indexed_at 있으면 Ask 패널에 ready=true 전달", () => {
    useVideoDetailMock.mockReturnValue({
      video: { ...sample, indexed_at: "2026-05-28" },
      isLoading: false,
      error: null,
      refetch: vi.fn(),
    });
    render(<VideoDetailPage />);
    expect(askPanelPropsMock).toHaveBeenCalledWith(
      expect.objectContaining({ ready: true }),
    );
  });

  it("404 → 노트 못 찾음 + 라이브러리 링크(다시 시도 없음)", () => {
    useVideoDetailMock.mockReturnValue({
      video: null,
      isLoading: false,
      error: new ApiError(404, "video_not_found", "x", false, ""),
      refetch: vi.fn(),
    });
    render(<VideoDetailPage />);
    expect(screen.getByText("노트를 찾을 수 없어요")).toBeInTheDocument();
    expect(
      screen.getByText("이미 삭제되었거나 잘못된 주소예요."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "홈으로" }),
    ).toHaveAttribute("href", "/");
    expect(
      screen.queryByRole("button", { name: "다시 시도" }),
    ).not.toBeInTheDocument();
  });

  it("기타 에러 → 일반 안내 + '다시 시도' 클릭 시 refetch 호출", () => {
    const refetchMock = vi.fn();
    useVideoDetailMock.mockReturnValue({
      video: null,
      isLoading: false,
      error: new ApiError(500, "internal_error", "x", false, ""),
      refetch: refetchMock,
    });
    render(<VideoDetailPage />);
    expect(screen.getByText("노트를 불러오지 못했어요")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "잠시 후 다시 시도해주세요.",
    );
    fireEvent.click(screen.getByRole("button", { name: "다시 시도" }));
    expect(refetchMock).toHaveBeenCalledTimes(1);
    expect(
      screen.getByRole("link", { name: "홈으로" }),
    ).toHaveAttribute("href", "/");
  });

  it("401 auth_required → signOut + /login 리다이렉트(에러 화면 미노출)", async () => {
    signOutMock.mockResolvedValue(undefined);
    useVideoDetailMock.mockReturnValue({
      video: null,
      isLoading: false,
      error: new ApiError(401, "auth_required", "expired", false, ""),
      refetch: vi.fn(),
    });
    render(<VideoDetailPage />);
    await waitFor(() => {
      expect(signOutMock).toHaveBeenCalledTimes(1);
      expect(routerReplaceMock).toHaveBeenCalledWith("/login");
    });
    // 토큰 만료는 에러 화면 대신 리다이렉트만 — 노트 관련 안내 미노출.
    expect(screen.queryByText("노트를 불러오지 못했어요")).not.toBeInTheDocument();
    expect(screen.queryByText("노트를 찾을 수 없어요")).not.toBeInTheDocument();
  });
});

import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import VideoDetailPage from "@/app/(authed)/videos/[id]/page";
import { ApiError } from "@/lib/api/errors";
import type { VideoDetail } from "@/lib/api/videos";

vi.mock("next/link", () => ({
  default: ({
    children,
    href,
  }: {
    children: React.ReactNode;
    href: string;
  }) => <a href={href}>{children}</a>,
}));

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "abc" }),
}));

const useVideoDetailMock = vi.fn();
vi.mock("@/lib/hooks/use-video-detail", () => ({
  useVideoDetail: () => useVideoDetailMock(),
}));

const sample: VideoDetail = {
  video_id: "abc",
  title: "샘플 제목",
  duration_sec: 125,
  indexed_at: null,
  chapters: [],
};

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

  it("정상 시 iframe·제목·메타·placeholder 렌더", () => {
    useVideoDetailMock.mockReturnValue({
      video: sample,
      isLoading: false,
      error: null,
    });
    render(<VideoDetailPage />);
    expect(screen.getByText("샘플 제목")).toBeInTheDocument();
    expect(screen.getByText("2분 5초")).toBeInTheDocument();
    expect(screen.getByText("준비 중")).toBeInTheDocument();
    expect(
      screen.getByText("영상의 주요 챕터를 자동으로 정리해 보여드릴게요."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("영상에 질문하면 정확한 구간과 함께 답해드릴게요!"),
    ).toBeInTheDocument();
    const iframe = screen.getByTitle("샘플 제목") as HTMLIFrameElement;
    expect(iframe.tagName).toBe("IFRAME");
    expect(iframe.src).toBe("https://www.youtube-nocookie.com/embed/abc");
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

  it("404 → 노트 못 찾음 + 홈 링크", () => {
    useVideoDetailMock.mockReturnValue({
      video: null,
      isLoading: false,
      error: new ApiError(404, "video_not_found", "x", false, ""),
    });
    render(<VideoDetailPage />);
    expect(screen.getByText("노트를 찾을 수 없어요")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "홈으로 돌아가기" }),
    ).toHaveAttribute("href", "/");
  });

  it("기타 에러 → 일반 안내", () => {
    useVideoDetailMock.mockReturnValue({
      video: null,
      isLoading: false,
      error: new ApiError(500, "internal_error", "x", false, ""),
    });
    render(<VideoDetailPage />);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "잠시 후 다시 시도해주세요.",
    );
  });
});

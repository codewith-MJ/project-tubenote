import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ChapterList } from "@/components/chapter-list";
import type { Chapter } from "@/lib/api/videos";

function makeChapter(overrides: Partial<Chapter> = {}): Chapter {
  return {
    chapter_index: 0,
    title: "도입부",
    start_sec: 0,
    end_sec: 130,
    ...overrides,
  };
}

describe("ChapterList", () => {
  it("'목차' 헤더와 챕터 줄 수만큼 렌더", () => {
    const chapters = [
      makeChapter({ chapter_index: 0, title: "도입부", start_sec: 0 }),
      makeChapter({ chapter_index: 1, title: "핵심 개념", start_sec: 130 }),
    ];
    render(<ChapterList chapters={chapters} />);
    expect(screen.getByText("목차")).toBeInTheDocument();
    expect(screen.getByText("도입부")).toBeInTheDocument();
    expect(screen.getByText("핵심 개념")).toBeInTheDocument();
  });

  it("제목만 표시하고 타임스탬프는 노출하지 않음", () => {
    render(
      <ChapterList chapters={[makeChapter({ title: "핵심 개념", start_sec: 130 })]} />,
    );
    expect(screen.getByText("핵심 개념")).toBeInTheDocument();
    expect(screen.queryByText("02:10")).not.toBeInTheDocument();
    expect(screen.queryByText(/\d{1,2}:\d{2}/)).not.toBeInTheDocument();
  });

  it("클릭 가능한 요소(button/link)가 없음", () => {
    render(<ChapterList chapters={[makeChapter()]} />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("빈 배열이어도 '목차' 헤더와 안내 문구는 유지", () => {
    render(<ChapterList chapters={[]} />);
    expect(screen.getByText("목차")).toBeInTheDocument();
    expect(screen.getByText("아직 목차가 없어요.")).toBeInTheDocument();
    expect(screen.queryByText("도입부")).not.toBeInTheDocument();
  });
});

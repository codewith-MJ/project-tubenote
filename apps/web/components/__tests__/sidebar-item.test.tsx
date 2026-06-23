import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { SidebarItem } from "@/components/sidebar-item";
import type { LibraryItem } from "@/lib/api/videos";

vi.mock("next/link", () => ({
  default: ({
    children,
    href,
    ...rest
  }: {
    children: React.ReactNode;
    href: string;
  } & React.AnchorHTMLAttributes<HTMLAnchorElement>) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

// 다이얼로그는 stub — sidebar-item의 책임은 "휴지통→다이얼로그 open 배선"이지
// 다이얼로그 내부가 아니다(내부는 remove-from-library-dialog.test에서 검증).
vi.mock("@/components/remove-from-library-dialog", () => ({
  RemoveFromLibraryDialog: ({ open }: { open: boolean }) => (
    <div data-testid="remove-dialog" data-open={open ? "true" : "false"} />
  ),
}));

function makeItem(overrides: Partial<LibraryItem> = {}): LibraryItem {
  return {
    video_id: "abc123",
    title: "예시 제목",
    indexed_at: "2026-05-28T00:00:00Z",
    added_at: "2026-05-28T00:00:00Z",
    status: "ready",
    job_id: null,
    ...overrides,
  };
}

describe("SidebarItem", () => {
  it("status='indexing'이면 '준비 중' 뱃지 표시", () => {
    render(<SidebarItem item={makeItem({ status: "indexing" })} isSelected={false} />);
    expect(screen.getByText("준비 중")).toBeInTheDocument();
    expect(screen.queryByText("실패")).not.toBeInTheDocument();
  });

  it("status='failed'이면 '실패' 뱃지 표시", () => {
    render(<SidebarItem item={makeItem({ status: "failed" })} isSelected={false} />);
    expect(screen.getByText("실패")).toBeInTheDocument();
    expect(screen.queryByText("준비 중")).not.toBeInTheDocument();
  });

  it("status='ready'이면 뱃지 미표시", () => {
    render(<SidebarItem item={makeItem({ status: "ready" })} isSelected={false} />);
    expect(screen.queryByText("준비 중")).not.toBeInTheDocument();
    expect(screen.queryByText("실패")).not.toBeInTheDocument();
  });

  it("justCompleted + ready면 '준비 완료' 뱃지 표시", () => {
    render(
      <SidebarItem
        item={makeItem({ status: "ready" })}
        isSelected={false}
        justCompleted
      />,
    );
    expect(screen.getByText("준비 완료")).toBeInTheDocument();
  });

  it("justCompleted 아님 + ready면 뱃지 미표시", () => {
    render(
      <SidebarItem
        item={makeItem({ status: "ready" })}
        isSelected={false}
        justCompleted={false}
      />,
    );
    expect(screen.queryByText("준비 완료")).not.toBeInTheDocument();
  });

  it("justCompleted라도 status='indexing'이면 '준비 중'만, '준비 완료' 미표시", () => {
    render(
      <SidebarItem
        item={makeItem({ status: "indexing" })}
        isSelected={false}
        justCompleted
      />,
    );
    expect(screen.getByText("준비 중")).toBeInTheDocument();
    expect(screen.queryByText("준비 완료")).not.toBeInTheDocument();
  });

  it("isSelected=true면 aria-current='page'", () => {
    render(<SidebarItem item={makeItem()} isSelected={true} />);
    expect(screen.getByRole("link")).toHaveAttribute("aria-current", "page");
  });

  it("href는 /videos/{video_id}", () => {
    render(<SidebarItem item={makeItem({ video_id: "xyz" })} isSelected={false} />);
    expect(screen.getByRole("link")).toHaveAttribute("href", "/videos/xyz");
  });

  it("제목에 line-clamp-2 적용", () => {
    render(<SidebarItem item={makeItem({ title: "긴 제목" })} isSelected={false} />);
    expect(screen.getByText("긴 제목")).toHaveClass("line-clamp-2");
  });

  it("휴지통 버튼이 제목 기반 aria-label로 노출", () => {
    render(<SidebarItem item={makeItem({ title: "내 영상" })} isSelected={false} />);
    expect(
      screen.getByRole("button", { name: "내 영상 제거" }),
    ).toBeInTheDocument();
  });

  it("휴지통 버튼은 링크 밖 형제 — 클릭이 내비게이션을 트리거하지 않음", () => {
    render(<SidebarItem item={makeItem({ title: "내 영상" })} isSelected={false} />);
    const link = screen.getByRole("link");
    const trigger = screen.getByRole("button", { name: "내 영상 제거" });
    expect(link).not.toContainElement(trigger);
  });

  it("휴지통 버튼 클릭 시 제거 다이얼로그가 열림", () => {
    render(<SidebarItem item={makeItem({ title: "내 영상" })} isSelected={false} />);
    expect(screen.getByTestId("remove-dialog")).toHaveAttribute(
      "data-open",
      "false",
    );
    fireEvent.click(screen.getByRole("button", { name: "내 영상 제거" }));
    expect(screen.getByTestId("remove-dialog")).toHaveAttribute(
      "data-open",
      "true",
    );
  });
});

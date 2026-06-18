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

// dropdown-menu(Base UI 포털)는 jsdom에서 불안정 → 패스스루 mock.
// 트리거는 render Button의 aria-label만 살려 plain button으로, 메뉴 항목은 항상 렌더.
vi.mock("@/components/ui/dropdown-menu", () => ({
  DropdownMenu: ({ children }: { children: React.ReactNode }) => (
    <>{children}</>
  ),
  DropdownMenuTrigger: ({
    render,
    children,
  }: {
    render?: { props?: { "aria-label"?: string } };
    children: React.ReactNode;
  }) => <button aria-label={render?.props?.["aria-label"]}>{children}</button>,
  DropdownMenuContent: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  DropdownMenuItem: ({
    children,
    onClick,
  }: {
    children: React.ReactNode;
    onClick?: () => void;
  }) => <button onClick={onClick}>{children}</button>,
}));

// 다이얼로그는 stub — sidebar-item의 책임은 "케밥→다이얼로그 open 배선"이지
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
    ...overrides,
  };
}

describe("SidebarItem", () => {
  it("indexed_at null이면 '준비 중' 뱃지 표시", () => {
    render(<SidebarItem item={makeItem({ indexed_at: null })} isSelected={false} />);
    expect(screen.getByText("준비 중")).toBeInTheDocument();
  });

  it("indexed_at 값이 있으면 뱃지 미표시", () => {
    render(<SidebarItem item={makeItem()} isSelected={false} />);
    expect(screen.queryByText("준비 중")).not.toBeInTheDocument();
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

  it("⋮ 메뉴 트리거가 제목 기반 aria-label로 노출", () => {
    render(<SidebarItem item={makeItem({ title: "내 영상" })} isSelected={false} />);
    expect(
      screen.getByRole("button", { name: "내 영상 메뉴" }),
    ).toBeInTheDocument();
  });

  it("⋮ 트리거는 링크 밖 형제 — 클릭이 내비게이션을 트리거하지 않음", () => {
    render(<SidebarItem item={makeItem({ title: "내 영상" })} isSelected={false} />);
    const link = screen.getByRole("link");
    const trigger = screen.getByRole("button", { name: "내 영상 메뉴" });
    expect(link).not.toContainElement(trigger);
  });

  it("'제거' 선택 시 제거 다이얼로그가 열림", () => {
    render(<SidebarItem item={makeItem()} isSelected={false} />);
    expect(screen.getByTestId("remove-dialog")).toHaveAttribute(
      "data-open",
      "false",
    );
    fireEvent.click(screen.getByRole("button", { name: "제거" }));
    expect(screen.getByTestId("remove-dialog")).toHaveAttribute(
      "data-open",
      "true",
    );
  });
});

import { render, screen } from "@testing-library/react";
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
});

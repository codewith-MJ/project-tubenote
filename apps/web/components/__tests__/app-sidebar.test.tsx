import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AppSidebar } from "@/components/app-sidebar";
import type { LibraryItem } from "@/lib/api/videos";
import type { ApiError } from "@/lib/api/errors";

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
  usePathname: () => "/",
}));

const useLibraryMock = vi.fn();
const useSidebarStateMock = vi.fn();

vi.mock("@/lib/hooks/library-context", () => ({
  useLibraryContext: () => useLibraryMock(),
}));

vi.mock("@/lib/hooks/use-sidebar-state", () => ({
  useSidebarState: () => useSidebarStateMock(),
}));

function setLib(
  items: LibraryItem[],
  isLoading: boolean,
  error: ApiError | null = null,
) {
  useLibraryMock.mockReturnValue({
    items,
    isLoading,
    error,
    refetch: vi.fn(),
  });
}

beforeEach(() => {
  useSidebarStateMock.mockReturnValue({
    isOpen: true,
    isMobile: false,
    toggle: vi.fn(),
    open: vi.fn(),
    close: vi.fn(),
  });
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("AppSidebar", () => {
  it("로딩 중이면 스켈레톤 노출", () => {
    setLib([], true);
    render(<AppSidebar />);
    expect(screen.getByLabelText("로딩 중")).toBeInTheDocument();
  });

  it("빈 배열이면 안내 메시지", () => {
    setLib([], false);
    render(<AppSidebar />);
    expect(screen.getByText("아직 노트가 없어요")).toBeInTheDocument();
  });

  it("항목 N개면 N개 렌더", () => {
    setLib(
      [
        {
          video_id: "a",
          title: "A",
          indexed_at: null,
          added_at: "2026-05-28",
        },
        {
          video_id: "b",
          title: "B",
          indexed_at: "2026-05-28",
          added_at: "2026-05-28",
        },
      ],
      false,
    );
    render(<AppSidebar />);
    expect(screen.getByText("A")).toBeInTheDocument();
    expect(screen.getByText("B")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
  });

  it("에러 시 안내", () => {
    setLib([], false, { message: "x" } as ApiError);
    render(<AppSidebar />);
    expect(screen.getByText("목록을 불러오지 못했어요.")).toBeInTheDocument();
  });

  it("isOpen=false면 콘텐츠 미렌더 (desktop)", () => {
    useSidebarStateMock.mockReturnValue({
      isOpen: false,
      isMobile: false,
      toggle: vi.fn(),
      open: vi.fn(),
      close: vi.fn(),
    });
    setLib([], false);
    render(<AppSidebar />);
    expect(screen.queryByText("내 튜브노트")).not.toBeInTheDocument();
  });
});

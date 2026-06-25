import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AppSidebar } from "@/components/app-sidebar";
import type { LibraryItem } from "@/lib/api/videos";
import type { ApiError } from "@/lib/api/errors";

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

let mockPathname = "/";
vi.mock("next/navigation", () => ({
  usePathname: () => mockPathname,
}));

// SidebarItem 내부의 제거 다이얼로그는 라우터·쿼리 클라이언트를 요구한다.
// 이 테스트의 관심사는 목록 렌더라 다이얼로그는 stub으로 둔다.
vi.mock("@/components/remove-from-library-dialog", () => ({
  RemoveFromLibraryDialog: () => null,
}));

const useLibraryMock = vi.fn();
const useSidebarStateMock = vi.fn();

vi.mock("@/lib/hooks/library-context", () => ({
  useLibraryContext: () => useLibraryMock(),
}));

vi.mock("@/lib/hooks/use-sidebar-state", () => ({
  useSidebarState: () => useSidebarStateMock(),
}));

// 배지 표시 로직 자체는 sidebar-item.test 가 검증하므로, 여기선 빈 집합으로 두어
// AppSidebar 가 useJobWatcher 를 호출해도 기존 케이스가 깨지지 않게만 한다.
vi.mock("@/components/job-watcher-provider", () => ({
  useJobWatcher: () => ({ justCompletedIds: new Set<string>() }),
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
  mockPathname = "/";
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
  it("헤더에 새 노트 버튼(홈 링크) 노출", () => {
    setLib([], false);
    render(<AppSidebar />);
    const link = screen.getByRole("link", { name: "새 노트 만들기" });
    expect(link).toHaveAttribute("href", "/");
  });

  it("로딩 중이어도 새 노트 버튼은 노출", () => {
    setLib([], true);
    render(<AppSidebar />);
    expect(screen.getByRole("link", { name: "새 노트 만들기" })).toBeInTheDocument();
  });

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
          status: "indexing",
          job_id: null,
        },
        {
          video_id: "b",
          title: "B",
          indexed_at: "2026-05-28",
          added_at: "2026-05-28",
          status: "ready",
          job_id: null,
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

  it("/videos/{id} 경로면 해당 항목 aria-current=page", () => {
    mockPathname = "/videos/b";
    setLib(
      [
        {
          video_id: "a",
          title: "A",
          indexed_at: "2026-05-28",
          added_at: "2026-05-28",
          status: "ready",
          job_id: null,
        },
        {
          video_id: "b",
          title: "B",
          indexed_at: "2026-05-28",
          added_at: "2026-05-28",
          status: "ready",
          job_id: null,
        },
      ],
      false,
    );
    render(<AppSidebar />);
    const links = screen.getAllByRole("link");
    const aLink = links.find((l) => l.getAttribute("href") === "/videos/a");
    const bLink = links.find((l) => l.getAttribute("href") === "/videos/b");
    expect(bLink).toHaveAttribute("aria-current", "page");
    expect(aLink).not.toHaveAttribute("aria-current");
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

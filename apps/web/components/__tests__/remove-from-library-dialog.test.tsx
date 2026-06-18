import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RemoveFromLibraryDialog } from "@/components/remove-from-library-dialog";
import type { LibraryItem } from "@/lib/api/videos";

// 실제 alert-dialog(Base UI 포털/포커스)는 jsdom에서 불안정 → 패스스루 mock.
// open=true일 때 children을 렌더하고, Action은 onClick을 그대로 노출한다.
vi.mock("@/components/ui/alert-dialog", () => ({
  AlertDialog: ({
    open,
    onOpenChange,
    children,
  }: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    children: React.ReactNode;
  }) =>
    open ? (
      <div>
        <button data-testid="close-proxy" onClick={() => onOpenChange(false)}>
          close
        </button>
        {children}
      </div>
    ) : null,
  AlertDialogContent: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  AlertDialogHeader: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  AlertDialogFooter: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  AlertDialogTitle: ({ children }: { children: React.ReactNode }) => (
    <h2>{children}</h2>
  ),
  AlertDialogDescription: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  AlertDialogCancel: ({ children }: { children: React.ReactNode }) => (
    <button>{children}</button>
  ),
  AlertDialogAction: ({
    children,
    onClick,
  }: {
    children: React.ReactNode;
    onClick?: () => void;
  }) => <button onClick={onClick}>{children}</button>,
}));

const mutateMock = vi.fn();
vi.mock("@/lib/hooks/use-remove-from-library", () => ({
  useRemoveFromLibrary: () => ({ mutate: mutateMock }),
}));

function makeItem(overrides: Partial<LibraryItem> = {}): LibraryItem {
  return {
    video_id: "v1",
    title: "예시 영상",
    indexed_at: null,
    added_at: "2026-06-05",
    ...overrides,
  };
}

afterEach(() => {
  vi.clearAllMocks();
});

describe("RemoveFromLibraryDialog", () => {
  it("open=true면 제목·본문(제목 보간)·취소/제거 버튼 표시", () => {
    render(
      <RemoveFromLibraryDialog
        item={makeItem({ title: "예시 영상" })}
        open={true}
        onOpenChange={vi.fn()}
      />,
    );
    expect(screen.getByText("라이브러리에서 제거할까요?")).toBeInTheDocument();
    // 본문은 제목이 보간된 한 문단 → 컨테이너 textContent로 제목 포함을 확인.
    const description = screen.getByText(/질문·답변 기록도 삭제해요/);
    expect(description.textContent).toContain("예시 영상");
    expect(screen.getByRole("button", { name: "취소" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "제거" })).toBeInTheDocument();
  });

  it("open=false면 렌더 안 함", () => {
    render(
      <RemoveFromLibraryDialog
        item={makeItem()}
        open={false}
        onOpenChange={vi.fn()}
      />,
    );
    expect(
      screen.queryByText("라이브러리에서 제거할까요?"),
    ).not.toBeInTheDocument();
  });

  it("'제거' 클릭 시 video_id로 mutate 호출", () => {
    render(
      <RemoveFromLibraryDialog
        item={makeItem({ video_id: "vX" })}
        open={true}
        onOpenChange={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "제거" }));
    expect(mutateMock).toHaveBeenCalledWith("vX");
  });

  it("'취소' 클릭 시 mutate 미호출", () => {
    render(
      <RemoveFromLibraryDialog
        item={makeItem()}
        open={true}
        onOpenChange={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "취소" }));
    expect(mutateMock).not.toHaveBeenCalled();
  });

  it("닫기 시 onOpenChange(false) 전달", () => {
    const onOpenChange = vi.fn();
    render(
      <RemoveFromLibraryDialog
        item={makeItem()}
        open={true}
        onOpenChange={onOpenChange}
      />,
    );
    fireEvent.click(screen.getByTestId("close-proxy"));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});

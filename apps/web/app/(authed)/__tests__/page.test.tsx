import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import Home from "@/app/(authed)/page";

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
  useRouter: () => ({ replace: vi.fn() }),
}));

vi.mock("@/lib/hooks/use-session", () => ({
  useSession: () => ({
    session: { access_token: "tok" },
    user: { id: "u1" },
    isLoading: false,
  }),
}));

vi.mock("@/lib/hooks/library-context", () => ({
  useLibraryContext: () => ({
    items: [],
    isLoading: false,
    error: null,
    refetch: vi.fn(),
  }),
}));

vi.mock("@/lib/supabase/client", () => ({
  createClient: () => ({ auth: { signOut: vi.fn() } }),
}));

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

describe("Home (authed)", () => {
  it("헤드라인·부제·등록 폼 노출", () => {
    render(<Home />);
    expect(screen.getByText(/가장 빠른 방법/)).toBeInTheDocument();
    expect(
      screen.getByText(/검색·요약·질문할 수 있는 학습 노트를 만들어보세요/),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("유튜브 URL")).toBeInTheDocument();
  });

  it("빈 URL이면 제출 버튼 disabled", () => {
    render(<Home />);
    expect(
      screen.getByRole("button", { name: "노트 만들기" }),
    ).toBeDisabled();
  });
});

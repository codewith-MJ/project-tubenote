import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AppHeader } from "@/components/app-header";

vi.mock("next/link", () => ({
  default: ({
    children,
    href,
  }: {
    children: React.ReactNode;
    href: string;
  }) => <a href={href}>{children}</a>,
}));

const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
}));

const signOut = vi.fn().mockResolvedValue({ error: null });
vi.mock("@/lib/supabase/client", () => ({
  createClient: () => ({ auth: { signOut } }),
}));

const toggle = vi.fn();
vi.mock("@/lib/hooks/use-sidebar-state", () => ({
  useSidebarState: () => ({
    isOpen: true,
    isMobile: false,
    toggle,
    open: vi.fn(),
    close: vi.fn(),
  }),
}));

vi.mock("@/lib/hooks/use-session", () => ({
  useSession: () => ({
    session: null,
    user: { email: "minji@example.com", user_metadata: {} },
    isLoading: false,
  }),
}));

beforeEach(() => {
  replace.mockClear();
  signOut.mockClear();
  toggle.mockClear();
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("AppHeader", () => {
  it("로고 링크는 / 로 이동", () => {
    render(<AppHeader />);
    const link = screen.getByRole("link", { name: /TubeNote/ });
    expect(link).toHaveAttribute("href", "/");
  });

  it("토글 버튼 클릭 시 useSidebarState.toggle 호출", async () => {
    const user = userEvent.setup();
    render(<AppHeader />);
    await user.click(screen.getByRole("button", { name: "사이드바 토글" }));
    expect(toggle).toHaveBeenCalled();
  });

  it("프로필 메뉴 열면 이메일·로그아웃 노출", async () => {
    const user = userEvent.setup();
    render(<AppHeader />);
    await user.click(screen.getByRole("button", { name: "프로필 메뉴" }));
    expect(await screen.findByText("minji@example.com")).toBeInTheDocument();
    expect(screen.getByText("로그아웃")).toBeInTheDocument();
  });

  it("로그아웃 클릭 시 signOut + /login 이동", async () => {
    const user = userEvent.setup();
    render(<AppHeader />);
    await user.click(screen.getByRole("button", { name: "프로필 메뉴" }));
    await user.click(await screen.findByText("로그아웃"));
    expect(signOut).toHaveBeenCalled();
    expect(replace).toHaveBeenCalledWith("/login");
  });
});

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { RegisterForm } from "@/components/register-form";
import { ApiError } from "@/lib/api/errors";

const {
  registerVideoMock,
  refetchMock,
  useSessionMock,
  routerReplaceMock,
  signOutMock,
  toastSuccessMock,
  toastInfoMock,
  toastErrorMock,
} = vi.hoisted(() => ({
  registerVideoMock: vi.fn(),
  refetchMock: vi.fn(),
  useSessionMock: vi.fn(),
  routerReplaceMock: vi.fn(),
  signOutMock: vi.fn(),
  toastSuccessMock: vi.fn(),
  toastInfoMock: vi.fn(),
  toastErrorMock: vi.fn(),
}));

vi.mock("@/lib/api/videos", () => ({
  registerVideo: (...args: unknown[]) => registerVideoMock(...args),
}));

vi.mock("@/lib/hooks/library-context", () => ({
  useLibraryContext: () => ({
    items: [],
    isLoading: false,
    error: null,
    refetch: refetchMock,
  }),
}));

vi.mock("@/lib/hooks/use-session", () => ({
  useSession: () => useSessionMock(),
}));

vi.mock("@/lib/supabase/client", () => ({
  createClient: () => ({ auth: { signOut: signOutMock } }),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: routerReplaceMock }),
}));

vi.mock("sonner", () => ({
  toast: {
    success: toastSuccessMock,
    info: toastInfoMock,
    error: toastErrorMock,
  },
}));

const VALID_URL = "https://youtube.com/watch?v=abc";

beforeEach(() => {
  useSessionMock.mockReturnValue({
    session: { access_token: "tok" },
    user: { id: "u1" },
    isLoading: false,
  });
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("RegisterForm", () => {
  it("URL이 비어 있으면 버튼 disabled", () => {
    render(<RegisterForm />);
    expect(screen.getByRole("button", { name: "노트 만들기" })).toBeDisabled();
  });

  it("201 응답 → '영상을 분석하고 있어요' 토스트 + URL 초기화 + refetch 1회", async () => {
    registerVideoMock.mockResolvedValue({ status: 201, body: {} });
    const user = userEvent.setup();
    render(<RegisterForm />);

    await user.type(screen.getByLabelText("유튜브 URL"), VALID_URL);
    await user.click(screen.getByRole("button", { name: "노트 만들기" }));

    await waitFor(() => {
      expect(toastSuccessMock).toHaveBeenCalledTimes(1);
    });
    const [body, options] = toastSuccessMock.mock.calls[0] as [
      React.ReactElement,
      { duration?: number } | undefined,
    ];
    const { container } = render(body);
    expect(within(container).getByText("영상을 분석하고 있어요")).toBeInTheDocument();
    expect(
      within(container).getByText("노트가 준비되면 사용 가능해요."),
    ).toBeInTheDocument();
    expect(options?.duration).not.toBe(Infinity);
    expect(refetchMock).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText("유튜브 URL")).toHaveValue("");
  });

  it("202 응답 → 동일 토스트 + refetch", async () => {
    registerVideoMock.mockResolvedValue({ status: 202, body: {} });
    const user = userEvent.setup();
    render(<RegisterForm />);

    await user.type(screen.getByLabelText("유튜브 URL"), VALID_URL);
    await user.click(screen.getByRole("button", { name: "노트 만들기" }));

    await waitFor(() => {
      expect(toastSuccessMock).toHaveBeenCalledTimes(1);
    });
    const [body, options] = toastSuccessMock.mock.calls[0] as [
      React.ReactElement,
      { duration?: number } | undefined,
    ];
    const { container } = render(body);
    expect(within(container).getByText("영상을 분석하고 있어요")).toBeInTheDocument();
    expect(options?.duration).not.toBe(Infinity);
    expect(refetchMock).toHaveBeenCalledTimes(1);
  });

  it("200 + newly_added=true → '노트가 바로 준비됐어요' success 토스트 + refetch", async () => {
    registerVideoMock.mockResolvedValue({
      status: 200,
      body: { newly_added: true },
    });
    const user = userEvent.setup();
    render(<RegisterForm />);

    await user.type(screen.getByLabelText("유튜브 URL"), VALID_URL);
    await user.click(screen.getByRole("button", { name: "노트 만들기" }));

    await waitFor(() => {
      expect(toastSuccessMock).toHaveBeenCalledWith(
        "노트가 바로 준비됐어요",
        expect.objectContaining({
          description: "영상 내용을 지금 바로 물어볼 수 있어요.",
        }),
      );
    });
    expect(toastInfoMock).not.toHaveBeenCalled();
    expect(refetchMock).toHaveBeenCalledTimes(1);
  });

  it("200 + newly_added=false → '이미 노트에 있는 영상이에요' info 토스트 + refetch", async () => {
    registerVideoMock.mockResolvedValue({
      status: 200,
      body: { newly_added: false },
    });
    const user = userEvent.setup();
    render(<RegisterForm />);

    await user.type(screen.getByLabelText("유튜브 URL"), VALID_URL);
    await user.click(screen.getByRole("button", { name: "노트 만들기" }));

    await waitFor(() => {
      expect(toastInfoMock).toHaveBeenCalledWith(
        "이미 노트에 있는 영상이에요",
        expect.objectContaining({
          description: "노트에서 바로 이어서 질문할 수 있어요.",
        }),
      );
    });
    expect(toastSuccessMock).not.toHaveBeenCalled();
    expect(refetchMock).toHaveBeenCalledTimes(1);
  });

  it("400 invalid_url → 인라인 에러 노출 + URL 유지 + refetch 미호출", async () => {
    registerVideoMock.mockRejectedValue(
      new ApiError(400, "invalid_url", "bad", false, ""),
    );
    const user = userEvent.setup();
    render(<RegisterForm />);

    await user.type(screen.getByLabelText("유튜브 URL"), VALID_URL);
    await user.click(screen.getByRole("button", { name: "노트 만들기" }));

    expect(
      await screen.findByText("YouTube 영상 URL을 다시 확인해주세요."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("유튜브 URL")).toHaveValue(VALID_URL);
    expect(refetchMock).not.toHaveBeenCalled();
  });

  it("422 video_too_long → 인라인 에러", async () => {
    registerVideoMock.mockRejectedValue(
      new ApiError(422, "video_too_long", "too long", false, ""),
    );
    const user = userEvent.setup();
    render(<RegisterForm />);

    await user.type(screen.getByLabelText("유튜브 URL"), VALID_URL);
    await user.click(screen.getByRole("button", { name: "노트 만들기" }));

    expect(
      await screen.findByText("90분 이하 영상만 담을 수 있어요."),
    ).toBeInTheDocument();
  });

  it("401 auth_required → signOut + /login redirect", async () => {
    signOutMock.mockResolvedValue(undefined);
    registerVideoMock.mockRejectedValue(
      new ApiError(401, "auth_required", "expired", false, ""),
    );
    const user = userEvent.setup();
    render(<RegisterForm />);

    await user.type(screen.getByLabelText("유튜브 URL"), VALID_URL);
    await user.click(screen.getByRole("button", { name: "노트 만들기" }));

    await waitFor(() => {
      expect(signOutMock).toHaveBeenCalledTimes(1);
      expect(routerReplaceMock).toHaveBeenCalledWith("/login");
    });
  });

  it("네트워크 에러(fetch reject) → 인라인 에러", async () => {
    registerVideoMock.mockRejectedValue(new Error("network"));
    const user = userEvent.setup();
    render(<RegisterForm />);

    await user.type(screen.getByLabelText("유튜브 URL"), VALID_URL);
    await user.click(screen.getByRole("button", { name: "노트 만들기" }));

    expect(
      await screen.findByText("연결을 확인하고 다시 시도해주세요."),
    ).toBeInTheDocument();
  });

  it("제출 중 input·button disabled", async () => {
    let resolveFn: (v: unknown) => void = () => {};
    registerVideoMock.mockReturnValue(
      new Promise((resolve) => {
        resolveFn = resolve;
      }),
    );
    const user = userEvent.setup();
    render(<RegisterForm />);

    await user.type(screen.getByLabelText("유튜브 URL"), VALID_URL);
    await user.click(screen.getByRole("button", { name: "노트 만들기" }));

    await waitFor(() => {
      expect(screen.getByLabelText("유튜브 URL")).toBeDisabled();
      expect(screen.getByRole("button", { name: /만드는 중/ })).toBeDisabled();
    });

    resolveFn({ status: 201, body: {} });
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: "노트 만들기" }),
      ).toBeInTheDocument();
    });
  });
});

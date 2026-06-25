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
  routerPushMock,
  signOutMock,
  toastSuccessMock,
  toastInfoMock,
  toastErrorMock,
  toastDismissMock,
  toastCustomMock,
} = vi.hoisted(() => ({
  registerVideoMock: vi.fn(),
  refetchMock: vi.fn(),
  useSessionMock: vi.fn(),
  routerReplaceMock: vi.fn(),
  routerPushMock: vi.fn(),
  signOutMock: vi.fn(),
  toastSuccessMock: vi.fn(),
  toastInfoMock: vi.fn(),
  toastErrorMock: vi.fn(),
  toastDismissMock: vi.fn(),
  toastCustomMock: vi.fn(),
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
  useRouter: () => ({ replace: routerReplaceMock, push: routerPushMock }),
}));

vi.mock("sonner", () => ({
  toast: {
    success: toastSuccessMock,
    info: toastInfoMock,
    error: toastErrorMock,
    dismiss: toastDismissMock,
    custom: toastCustomMock,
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
      expect(toastCustomMock).toHaveBeenCalledTimes(1);
    });
    const render0 = toastCustomMock.mock.calls[0][0] as (
      id: string,
    ) => React.ReactElement;
    const { container } = render(render0("tid"));
    expect(within(container).getByText("영상을 분석하고 있어요")).toBeInTheDocument();
    expect(
      within(container).getByText("노트가 준비되면 사용 가능해요."),
    ).toBeInTheDocument();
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
      expect(toastCustomMock).toHaveBeenCalledTimes(1);
    });
    const render0 = toastCustomMock.mock.calls[0][0] as (
      id: string,
    ) => React.ReactElement;
    const { container } = render(render0("tid"));
    expect(within(container).getByText("영상을 분석하고 있어요")).toBeInTheDocument();
    expect(refetchMock).toHaveBeenCalledTimes(1);
  });

  it("200 + newly_added=true → '노트가 바로 준비됐어요' 클릭 토스트 + 클릭 시 상세 이동", async () => {
    registerVideoMock.mockResolvedValue({
      status: 200,
      body: { newly_added: true, video_id: "vid-1" },
    });
    const user = userEvent.setup();
    render(<RegisterForm />);

    await user.type(screen.getByLabelText("유튜브 URL"), VALID_URL);
    await user.click(screen.getByRole("button", { name: "노트 만들기" }));

    await waitFor(() => {
      expect(toastCustomMock).toHaveBeenCalledTimes(1);
    });
    expect(refetchMock).toHaveBeenCalledTimes(1);

    // toast.custom 은 (id)=>JSX 렌더 콜백을 받는다. 그 콜백을 렌더해 클릭하면 상세로 이동.
    const render0 = toastCustomMock.mock.calls[0][0] as (
      id: string,
    ) => React.ReactElement;
    const { container } = render(render0("tid"));
    expect(
      within(container).getByText("노트가 바로 준비됐어요"),
    ).toBeInTheDocument();
    // 토스트엔 보기(이동)·닫기(X) 두 버튼이 있다. 본문(보기) 버튼을 클릭하면 상세로 이동.
    await user.click(
      within(container).getByRole("button", { name: /노트가 바로 준비됐어요/ }),
    );
    expect(routerPushMock).toHaveBeenCalledWith("/videos/vid-1");
    expect(toastDismissMock).toHaveBeenCalledWith("tid");
  });

  it("200 + newly_added=false → '이미 노트에 있는 영상이에요' 클릭 토스트 + 클릭 시 상세 이동", async () => {
    registerVideoMock.mockResolvedValue({
      status: 200,
      body: { newly_added: false, video_id: "vid-2" },
    });
    const user = userEvent.setup();
    render(<RegisterForm />);

    await user.type(screen.getByLabelText("유튜브 URL"), VALID_URL);
    await user.click(screen.getByRole("button", { name: "노트 만들기" }));

    await waitFor(() => {
      expect(toastCustomMock).toHaveBeenCalledTimes(1);
    });
    expect(refetchMock).toHaveBeenCalledTimes(1);

    const render0 = toastCustomMock.mock.calls[0][0] as (
      id: string,
    ) => React.ReactElement;
    const { container } = render(render0("tid"));
    expect(
      within(container).getByText("이미 노트에 있는 영상이에요"),
    ).toBeInTheDocument();
    await user.click(
      within(container).getByRole("button", {
        name: /이미 노트에 있는 영상이에요/,
      }),
    );
    expect(routerPushMock).toHaveBeenCalledWith("/videos/vid-2");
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

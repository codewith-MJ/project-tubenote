import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AskPanel } from "@/components/ask-panel";
import type { AskMessage } from "@/lib/hooks/use-ask";

// useAsk 는 별도 단위(F3)에서 검증됨 — 패널은 표현(렌더·상호작용)만 책임지므로
// 훅을 모킹해 messages/isStreaming 을 주입하고 ask 호출만 확인한다.
const askMock = vi.fn();
const useAskMock = vi.fn();
vi.mock("@/lib/hooks/use-ask", () => ({
  useAsk: (videoId: string) => useAskMock(videoId),
}));

function setupHook(messages: AskMessage[] = [], isStreaming = false) {
  useAskMock.mockReturnValue({ messages, ask: askMock, isStreaming });
}

beforeEach(() => {
  setupHook();
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("AskPanel", () => {
  it("미인덱싱(ready=false)이면 안내문 노출 + 입력·전송 비활성", () => {
    render(<AskPanel videoId="v1" ready={false} onSeek={vi.fn()} />);

    expect(
      screen.getByText("영상 분석이 끝나면 질문할 수 있어요"),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("질문 입력")).toBeDisabled();
    expect(screen.getByLabelText("질문 보내기")).toBeDisabled();
  });

  it("ready=true·메시지 없으면 준비 안내 노출 + 입력 활성", () => {
    render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

    expect(
      screen.getByText("영상에 질문하면 정확한 구간과 함께 답해드릴게요!"),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("질문 입력")).not.toBeDisabled();
  });

  it("질문 입력 후 전송 버튼 클릭 → ask 호출", async () => {
    const user = userEvent.setup();
    render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

    await user.type(screen.getByLabelText("질문 입력"), "핵심이 뭐야?");
    await user.click(screen.getByLabelText("질문 보내기"));

    expect(askMock).toHaveBeenCalledWith("핵심이 뭐야?");
  });

  it("Enter 로 전송, Shift+Enter 는 전송하지 않음", async () => {
    const user = userEvent.setup();
    render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);
    const input = screen.getByLabelText("질문 입력");

    await user.type(input, "질문1{Shift>}{Enter}{/Shift}");
    expect(askMock).not.toHaveBeenCalled();

    await user.type(input, "{Enter}");
    expect(askMock).toHaveBeenCalledTimes(1);
    expect(askMock).toHaveBeenCalledWith("질문1\n");
  });

  it("빈 입력은 전송되지 않음(버튼 비활성)", async () => {
    const user = userEvent.setup();
    render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

    await user.type(screen.getByLabelText("질문 입력"), "   ");
    expect(screen.getByLabelText("질문 보내기")).toBeDisabled();
  });

  it("스트리밍 중에는 입력·전송 비활성", () => {
    setupHook([], true);
    render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

    expect(screen.getByLabelText("질문 입력")).toBeDisabled();
    expect(screen.getByLabelText("질문 보내기")).toBeDisabled();
  });

  it("user·assistant 메시지를 본문과 함께 렌더", () => {
    setupHook([
      { id: "m0", role: "user", content: "이 영상 요약해줘" },
      {
        id: "m1",
        role: "assistant",
        content: "핵심은 [02:10] 부분이에요.",
        citations: [],
        errorCode: null,
        status: "done",
      },
    ]);
    render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

    expect(screen.getByText("이 영상 요약해줘")).toBeInTheDocument();
    expect(screen.getByText("핵심은 [02:10] 부분이에요.")).toBeInTheDocument();
  });

  it("done + citations → 칩 렌더, 클릭 시 anchor_sec 으로 onSeek", async () => {
    const user = userEvent.setup();
    const onSeek = vi.fn();
    setupHook([
      {
        id: "m1",
        role: "assistant",
        content: "답변",
        citations: [
          { chunk_id: "c1", quote: "그 부분", anchor_sec: 130 },
          { chunk_id: "c2", quote: "다른 부분", anchor_sec: 5400 },
        ],
        errorCode: null,
        status: "done",
      },
    ]);
    render(<AskPanel videoId="v1" ready onSeek={onSeek} />);

    const chip = screen.getByRole("button", { name: "[02:10] 구간으로 이동" });
    expect(chip).toHaveTextContent("[02:10]");
    expect(
      screen.getByRole("button", { name: "[90:00] 구간으로 이동" }),
    ).toBeInTheDocument();

    await user.click(chip);
    expect(onSeek).toHaveBeenCalledWith(130);
  });

  it("스트리밍 중 본문이 비어 있으면 '작성 중' 표시", () => {
    setupHook([
      {
        id: "m1",
        role: "assistant",
        content: "",
        citations: [],
        errorCode: null,
        status: "streaming",
      },
    ]);
    render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);
    expect(screen.getByLabelText("답변을 작성하고 있어요")).toBeInTheDocument();
  });

  it("error 상태 → 코드 매핑 메시지 노출, 본문 미표시", () => {
    setupHook([
      {
        id: "m1",
        role: "assistant",
        content: "",
        citations: [],
        errorCode: "no_grounding",
        status: "error",
      },
    ]);
    render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

    expect(screen.getByRole("alert")).toHaveTextContent(
      "관련 내용을 찾지 못했어요. 질문을 바꿔서 다시 물어봐 주세요.",
    );
  });

  // jsdom 은 레이아웃이 없어 scroll 메트릭이 모두 0 이므로 컨테이너에 직접 주입한다.
  function mockScrollMetrics(
    el: HTMLElement,
    { scrollHeight, clientHeight, top }: { scrollHeight: number; clientHeight: number; top: number },
  ): ReturnType<typeof vi.fn> {
    let current = top;
    const setSpy = vi.fn((v: number) => {
      current = v;
    });
    Object.defineProperty(el, "scrollHeight", {
      configurable: true,
      get: () => scrollHeight,
    });
    Object.defineProperty(el, "clientHeight", {
      configurable: true,
      get: () => clientHeight,
    });
    Object.defineProperty(el, "scrollTop", {
      configurable: true,
      get: () => current,
      set: setSpy,
    });
    return setSpy;
  }

  function getScrollContainer(container: HTMLElement): HTMLElement {
    const el = container.querySelector<HTMLElement>(".overflow-y-auto");
    if (!el) throw new Error("scroll container not found");
    return el;
  }

  const userMsg = (id: string, content: string): AskMessage => ({
    id,
    role: "user",
    content,
  });

  it("바닥을 보고 있으면(pin) 메시지 갱신 시 맨 아래로 스크롤", () => {
    setupHook([userMsg("m0", "첫 질문")]);
    const { container, rerender } = render(
      <AskPanel videoId="v1" ready onSeek={vi.fn()} />,
    );
    // 바닥 근처(distanceFromBottom < threshold) → onScroll 로 pin 유지.
    const setSpy = mockScrollMetrics(getScrollContainer(container), {
      scrollHeight: 1000,
      clientHeight: 300,
      top: 700,
    });
    fireEvent.scroll(getScrollContainer(container));

    setupHook([userMsg("m0", "첫 질문"), userMsg("m1", "둘째 질문")]);
    rerender(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

    expect(setSpy).toHaveBeenLastCalledWith(1000);
  });

  it("위로 스크롤해 읽는 중이면(pin 해제) 메시지 갱신해도 끌어내리지 않음", () => {
    setupHook([userMsg("m0", "첫 질문")]);
    const { container, rerender } = render(
      <AskPanel videoId="v1" ready onSeek={vi.fn()} />,
    );
    // 위로 스크롤(distanceFromBottom = 1000-100-300 = 600 > threshold) → pin 해제.
    const setSpy = mockScrollMetrics(getScrollContainer(container), {
      scrollHeight: 1000,
      clientHeight: 300,
      top: 100,
    });
    fireEvent.scroll(getScrollContainer(container));
    setSpy.mockClear();

    setupHook([userMsg("m0", "첫 질문"), userMsg("m1", "둘째 질문")]);
    rerender(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

    expect(setSpy).not.toHaveBeenCalled();
  });
});

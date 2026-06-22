import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AskPanel } from "@/components/ask-panel";
import type { AskHistoryItem } from "@/lib/api/videos";
import type { AskMessage } from "@/lib/hooks/use-ask";

// useAsk 는 별도 단위(F3)에서 검증됨 — 패널은 표현(렌더·상호작용)만 책임지므로
// 훅을 모킹해 messages/isStreaming 을 주입하고 ask 호출만 확인한다.
const askMock = vi.fn();
const useAskMock = vi.fn();
vi.mock("@/lib/hooks/use-ask", () => ({
  useAsk: (videoId: string) => useAskMock(videoId),
}));

// useAskHistory 도 모킹한다 — 안 하면 패널이 내부 useSession+useInfiniteQuery 를 실행해
// (QueryClientProvider 없는) 기존 테스트가 전부 깨진다. 기본은 빈/로딩완료.
const useAskHistoryMock = vi.fn();
vi.mock("@/lib/hooks/use-ask-history", () => ({
  useAskHistory: (videoId: string) => useAskHistoryMock(videoId),
}));

function setupHook(messages: AskMessage[] = [], isStreaming = false) {
  useAskMock.mockReturnValue({ messages, ask: askMock, isStreaming });
}

function setupHistory(
  overrides: Partial<{
    items: AskHistoryItem[];
    isLoading: boolean;
    error: unknown;
    hasNextPage: boolean;
    fetchNextPage: () => Promise<unknown>;
    isFetchingNextPage: boolean;
  }> = {},
) {
  useAskHistoryMock.mockReturnValue({
    items: overrides.items ?? [],
    isLoading: overrides.isLoading ?? false,
    error: overrides.error ?? null,
    hasNextPage: overrides.hasNextPage ?? false,
    fetchNextPage: overrides.fetchNextPage ?? vi.fn().mockResolvedValue(undefined),
    isFetchingNextPage: overrides.isFetchingNextPage ?? false,
  });
}

function historyItem(
  overrides: Partial<AskHistoryItem> = {},
): AskHistoryItem {
  return {
    ask_id: "a1",
    query: "과거 질문",
    answer: "과거 답변",
    citations: null,
    route: "factual",
    latency_ms: 100,
    error_code: null,
    created_at: new Date(2026, 5, 18, 9, 0).toISOString(),
    ...overrides,
  };
}

beforeEach(() => {
  setupHook();
  setupHistory();
});

afterEach(() => {
  vi.clearAllMocks();
  vi.useRealTimers();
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

  const errorAssistant = (errorCode: string): AskMessage => ({
    id: "m1",
    role: "assistant",
    content: "",
    citations: [],
    errorCode,
    status: "error",
  });

  it("retryable 에러 → '다시 시도' 버튼, 클릭 시 직전 질문으로 ask 재호출", async () => {
    const user = userEvent.setup();
    setupHook([userMsg("m0", "재시도할 질문"), errorAssistant("internal_error")]);
    render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

    await user.click(screen.getByRole("button", { name: "다시 시도" }));
    expect(askMock).toHaveBeenCalledWith("재시도할 질문");
  });

  it("non-retryable 에러(no_grounding) → '다시 시도' 버튼 없음", () => {
    setupHook([userMsg("m0", "근거 없는 질문"), errorAssistant("no_grounding")]);
    render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

    expect(
      screen.queryByRole("button", { name: "다시 시도" }),
    ).not.toBeInTheDocument();
  });

  it("스트리밍 중에는 '다시 시도' 버튼 비활성(이중 제출 방지)", () => {
    setupHook([userMsg("m0", "재시도할 질문"), errorAssistant("internal_error")], true);
    render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

    expect(screen.getByRole("button", { name: "다시 시도" })).toBeDisabled();
  });

  describe("Ask 히스토리", () => {
    // 패널은 buildRenderEntries 에 new Date() 를 넘기므로 "오늘"을 고정해 날짜 라벨을 결정적으로 만든다.
    beforeEach(() => {
      vi.useFakeTimers();
      vi.setSystemTime(new Date(2026, 5, 18, 14, 0));
    });

    it("성공 기록을 답변·citation 칩과 함께 렌더", () => {
      setupHistory({
        items: [
          historyItem({
            ask_id: "h1",
            query: "이 영상 핵심은?",
            answer: "핵심은 도입부예요.",
            citations: [{ chunk_id: "c1", quote: "근거", anchor_sec: 130 }],
          }),
        ],
      });
      render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

      expect(screen.getByText("이 영상 핵심은?")).toBeInTheDocument();
      expect(screen.getByText("핵심은 도입부예요.")).toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "[02:10] 구간으로 이동" }),
      ).toBeInTheDocument();
    });

    it("에러 기록은 에러 문구만 — 흘린 초안 답변 비노출", () => {
      setupHistory({
        items: [
          historyItem({
            ask_id: "h1",
            error_code: "no_grounding",
            answer: "노출되면 안 되는 초안",
            citations: null,
          }),
        ],
      });
      render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

      expect(screen.getByRole("alert")).toHaveTextContent(
        "관련 내용을 찾지 못했어요. 질문을 바꿔서 다시 물어봐 주세요.",
      );
      expect(
        screen.queryByText("노출되면 안 되는 초안"),
      ).not.toBeInTheDocument();
    });

    it("같은 날 기록은 날짜 구분선 1개(오늘)", () => {
      setupHistory({
        items: [
          historyItem({ ask_id: "h1", created_at: new Date(2026, 5, 18, 8, 0).toISOString() }),
          historyItem({ ask_id: "h2", created_at: new Date(2026, 5, 18, 9, 0).toISOString() }),
        ],
      });
      render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);
      expect(screen.getAllByText("오늘")).toHaveLength(1);
    });

    it("다른 날 기록은 날짜별 구분선 — 어제·오늘 라벨", () => {
      setupHistory({
        items: [
          historyItem({ ask_id: "h1", created_at: new Date(2026, 5, 17, 20, 0).toISOString() }),
          historyItem({ ask_id: "h2", created_at: new Date(2026, 5, 18, 9, 0).toISOString() }),
        ],
      });
      render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);
      expect(screen.getByText("어제")).toBeInTheDocument();
      expect(screen.getByText("오늘")).toBeInTheDocument();
    });

    it("히스토리(과거)와 라이브 메시지가 한 스트림으로 공존", () => {
      setupHook([userMsg("m0", "방금 질문")]);
      setupHistory({ items: [historyItem({ ask_id: "h1", query: "과거 질문" })] });
      render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

      expect(screen.getByText("과거 질문")).toBeInTheDocument();
      expect(screen.getByText("방금 질문")).toBeInTheDocument();
    });

    it("불러오는 중(기록 없음)이면 스켈레톤, 안내 문구 미표시", () => {
      setupHistory({ isLoading: true });
      const { container } = render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

      expect(container.querySelector('[data-slot="skeleton"]')).toBeTruthy();
      expect(screen.queryByText(READY_HINT)).not.toBeInTheDocument();
    });

    it("불러오기 실패해도 비차단 — 배너 + 입력 활성 + 라이브 메시지 공존", () => {
      setupHook([userMsg("m0", "실패해도 가능한 질문")]);
      setupHistory({ error: { errorCode: "server_error" } });
      render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

      expect(screen.getByText("이전 기록을 불러오지 못했어요.")).toBeInTheDocument();
      expect(screen.getByLabelText("질문 입력")).not.toBeDisabled();
      expect(screen.getByText("실패해도 가능한 질문")).toBeInTheDocument();
    });

    it("히스토리·라이브 모두 없으면 기존 준비 안내 노출", () => {
      render(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);
      expect(screen.getByText(READY_HINT)).toBeInTheDocument();
    });

    describe("무한 스크롤", () => {
      const page1 = [
        historyItem({ ask_id: "p1a" }),
        historyItem({ ask_id: "p1b" }),
      ];

      it("맨 위 근처로 스크롤 + hasNextPage=true → fetchNextPage 호출", () => {
        const fetchNextPage = vi.fn().mockResolvedValue(undefined);
        setupHistory({ items: page1, hasNextPage: true, fetchNextPage });
        const { container } = render(
          <AskPanel videoId="v1" ready onSeek={vi.fn()} />,
        );

        mockScrollMetrics(getScrollContainer(container), {
          scrollHeight: 1000,
          clientHeight: 300,
          top: 10,
        });
        fireEvent.scroll(getScrollContainer(container));

        expect(fetchNextPage).toHaveBeenCalledTimes(1);
      });

      it("hasNextPage=false면 위로 스크롤해도 fetchNextPage 미호출", () => {
        const fetchNextPage = vi.fn().mockResolvedValue(undefined);
        setupHistory({ items: page1, hasNextPage: false, fetchNextPage });
        const { container } = render(
          <AskPanel videoId="v1" ready onSeek={vi.fn()} />,
        );

        mockScrollMetrics(getScrollContainer(container), {
          scrollHeight: 1000,
          clientHeight: 300,
          top: 10,
        });
        fireEvent.scroll(getScrollContainer(container));

        expect(fetchNextPage).not.toHaveBeenCalled();
      });

      it("isFetchingNextPage=true면 중복 호출 안 함", () => {
        const fetchNextPage = vi.fn().mockResolvedValue(undefined);
        setupHistory({
          items: page1,
          hasNextPage: true,
          isFetchingNextPage: true,
          fetchNextPage,
        });
        const { container } = render(
          <AskPanel videoId="v1" ready onSeek={vi.fn()} />,
        );

        mockScrollMetrics(getScrollContainer(container), {
          scrollHeight: 1000,
          clientHeight: 300,
          top: 10,
        });
        fireEvent.scroll(getScrollContainer(container));

        expect(fetchNextPage).not.toHaveBeenCalled();
      });

      it("바닥 근처면 hasNextPage=true여도 미호출 — 트리거는 '맨 위' 조건", () => {
        const fetchNextPage = vi.fn().mockResolvedValue(undefined);
        setupHistory({ items: page1, hasNextPage: true, fetchNextPage });
        const { container } = render(
          <AskPanel videoId="v1" ready onSeek={vi.fn()} />,
        );

        // top=700 → distanceFromBottom = 1000-700-300 = 0(바닥), scrollTop=700 > 임계값.
        mockScrollMetrics(getScrollContainer(container), {
          scrollHeight: 1000,
          clientHeight: 300,
          top: 700,
        });
        fireEvent.scroll(getScrollContainer(container));

        expect(fetchNextPage).not.toHaveBeenCalled();
      });

      it("로딩이 지연 시간을 넘기면 인디케이터 노출, 끝나면 미노출", () => {
        setupHistory({ items: page1, hasNextPage: true, isFetchingNextPage: true });
        const { rerender } = render(
          <AskPanel videoId="v1" ready onSeek={vi.fn()} />,
        );
        // 지연 임계값(250ms) 전에는 미노출 — 짧은 로딩 깜빡임 방지
        expect(
          screen.queryByText("이전 기록 불러오는 중…"),
        ).not.toBeInTheDocument();

        // 임계값 경과 후 노출
        act(() => {
          vi.advanceTimersByTime(300);
        });
        expect(screen.getByText("이전 기록 불러오는 중…")).toBeInTheDocument();

        setupHistory({
          items: page1,
          hasNextPage: true,
          isFetchingNextPage: false,
        });
        rerender(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);
        expect(
          screen.queryByText("이전 기록 불러오는 중…"),
        ).not.toBeInTheDocument();
      });

      it("로딩이 지연 시간 전에 끝나면 인디케이터가 아예 안 뜬다(깜빡임 방지)", () => {
        setupHistory({ items: page1, hasNextPage: true, isFetchingNextPage: true });
        const { rerender } = render(
          <AskPanel videoId="v1" ready onSeek={vi.fn()} />,
        );
        // 임계값(250ms) 전에 로딩 종료
        act(() => {
          vi.advanceTimersByTime(100);
        });
        setupHistory({
          items: page1,
          hasNextPage: true,
          isFetchingNextPage: false,
        });
        rerender(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);
        // 이후 시간이 더 지나도 끝까지 안 뜸
        act(() => {
          vi.advanceTimersByTime(300);
        });
        expect(
          screen.queryByText("이전 기록 불러오는 중…"),
        ).not.toBeInTheDocument();
      });

      it("prepend 후 scrollTop을 붙은 높이만큼 보정(앵커링)", () => {
        const fetchNextPage = vi.fn().mockResolvedValue(undefined);
        setupHistory({ items: page1, hasNextPage: true, fetchNextPage });
        const { container, rerender } = render(
          <AskPanel videoId="v1" ready onSeek={vi.fn()} />,
        );

        const el = getScrollContainer(container);
        const setSpy = mockScrollMetrics(el, {
          scrollHeight: 1000,
          clientHeight: 300,
          top: 10,
        });
        // 맨 위 근처 스크롤 → 트리거 + prevScrollHeight(1000) 캡처.
        fireEvent.scroll(el);
        expect(fetchNextPage).toHaveBeenCalledTimes(1);

        // 과거 묶음이 위에 붙어 높이가 1600으로 증가(같은 setSpy·current=10 유지).
        Object.defineProperty(el, "scrollHeight", {
          configurable: true,
          get: () => 1600,
        });
        setSpy.mockClear();
        setupHistory({
          items: [...page1, historyItem({ ask_id: "p2a" })],
          hasNextPage: false,
        });
        rerender(<AskPanel videoId="v1" ready onSeek={vi.fn()} />);

        // 10 + (1600 - 1000) = 610 — 붙은 높이만큼 내려 보던 위치 유지.
        expect(setSpy).toHaveBeenLastCalledWith(610);
      });
    });
  });
});

const READY_HINT = "영상에 질문하면 정확한 구간과 함께 답해드릴게요!";

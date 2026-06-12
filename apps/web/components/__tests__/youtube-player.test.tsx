import { act, render, waitFor } from "@testing-library/react";
import { createRef } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { YoutubePlayerHandle } from "@/components/youtube-player";

// window.YT 는 외부 스크립트가 주입하는 전역 → mock 위임으로 단위 검증한다.
// 모듈 레벨 싱글톤(apiReady) 격리를 위해 테스트마다 모듈을 리셋하고 동적 import 한다.
type FakePlayer = {
  seekTo: ReturnType<typeof vi.fn>;
  playVideo: ReturnType<typeof vi.fn>;
  cueVideoById: ReturnType<typeof vi.fn>;
  destroy: ReturnType<typeof vi.fn>;
  getIframe: () => HTMLIFrameElement;
};

function makeFakePlayer(): FakePlayer {
  return {
    seekTo: vi.fn(),
    playVideo: vi.fn(),
    cueVideoById: vi.fn(),
    destroy: vi.fn(),
    getIframe: () => document.createElement("iframe"),
  };
}

// autoReady=false 면 onReady 를 호출하지 않아 "준비 전" 상태를 재현한다.
function installYouTube(fake: FakePlayer, { autoReady = true } = {}) {
  // YT.Player 는 `new` 로 호출되므로 mock 도 생성자(일반 function)여야 한다.
  const Player = vi.fn(function (_el: HTMLElement, cfg: YT.PlayerOptions) {
    if (autoReady)
      cfg.events?.onReady?.({ target: fake } as unknown as YT.PlayerEvent);
    return fake;
  });
  window.YT = { Player } as unknown as typeof YT;
  return Player;
}

async function importPlayer() {
  return (await import("@/components/youtube-player")).YoutubePlayer;
}

beforeEach(() => {
  vi.resetModules();
});

afterEach(() => {
  vi.clearAllMocks();
  delete (window as Partial<Window>).YT;
  delete (window as Partial<Window>).onYouTubeIframeAPIReady;
});

describe("YoutubePlayer", () => {
  it("마운트 시 nocookie host·videoId·enablejsapi 로 Player 생성", async () => {
    const Player = installYouTube(makeFakePlayer());
    const YoutubePlayer = await importPlayer();

    render(<YoutubePlayer videoId="v1" title="제목" />);

    await waitFor(() => expect(Player).toHaveBeenCalledTimes(1));
    const [, config] = Player.mock.calls[0];
    expect(config).toMatchObject({
      videoId: "v1",
      host: "https://www.youtube-nocookie.com",
      playerVars: { enablejsapi: 1 },
    });
  });

  it("ready 후 ref.seekTo → seekTo(sec, true) + playVideo 호출", async () => {
    const fake = makeFakePlayer();
    const Player = installYouTube(fake);
    const YoutubePlayer = await importPlayer();
    const ref = createRef<YoutubePlayerHandle>();

    render(<YoutubePlayer videoId="v1" title="제목" ref={ref} />);
    await waitFor(() => expect(Player).toHaveBeenCalled());

    act(() => ref.current?.seekTo(130));

    expect(fake.seekTo).toHaveBeenCalledWith(130, true);
    expect(fake.playVideo).toHaveBeenCalledTimes(1);
  });

  it("준비 전(ready 전) seekTo 는 무시", async () => {
    const fake = makeFakePlayer();
    const Player = installYouTube(fake, { autoReady: false });
    const YoutubePlayer = await importPlayer();
    const ref = createRef<YoutubePlayerHandle>();

    render(<YoutubePlayer videoId="v1" title="제목" ref={ref} />);
    await waitFor(() => expect(Player).toHaveBeenCalled());

    act(() => ref.current?.seekTo(130));

    expect(fake.seekTo).not.toHaveBeenCalled();
    expect(fake.playVideo).not.toHaveBeenCalled();
  });

  it("언마운트 시 destroy 호출", async () => {
    const fake = makeFakePlayer();
    const Player = installYouTube(fake);
    const YoutubePlayer = await importPlayer();

    const { unmount } = render(<YoutubePlayer videoId="v1" title="제목" />);
    await waitFor(() => expect(Player).toHaveBeenCalled());

    unmount();

    expect(fake.destroy).toHaveBeenCalledTimes(1);
  });

  it("videoId 변경 시 Player 재생성 없이 cueVideoById(재생 안 함)", async () => {
    const fake = makeFakePlayer();
    const Player = installYouTube(fake);
    const YoutubePlayer = await importPlayer();

    const { rerender } = render(<YoutubePlayer videoId="v1" title="제목" />);
    await waitFor(() => expect(Player).toHaveBeenCalledTimes(1));

    rerender(<YoutubePlayer videoId="v2" title="제목" />);

    expect(fake.cueVideoById).toHaveBeenCalledWith("v2");
    expect(Player).toHaveBeenCalledTimes(1);
  });

  it("API 스크립트 로드 실패 시 console.error(사일런트 실패 아님)", async () => {
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    const YoutubePlayer = await importPlayer();

    render(<YoutubePlayer videoId="v1" title="제목" />);

    const script = await waitFor(() => {
      const el = document.querySelector<HTMLScriptElement>(
        'script[src*="iframe_api"]',
      );
      if (!el) throw new Error("script not appended yet");
      return el;
    });
    script.dispatchEvent(new Event("error"));

    await waitFor(() => expect(errorSpy).toHaveBeenCalled());
  });
});

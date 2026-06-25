"use client";

import { useEffect, useImperativeHandle, useRef } from "react";

// 외부(YouTube IFrame API 스크립트)가 런타임에 주입하는 전역. @types/youtube 는
// YT 네임스페이스만 선언하고 window 부착은 선언하지 않으므로 직접 보강한다.
declare global {
  interface Window {
    YT?: typeof YT;
    onYouTubeIframeAPIReady?: () => void;
  }
}

const YT_API_SRC = "https://www.youtube.com/iframe_api";
// 현행 iframe 과 동일한 privacy-enhanced(nocookie) 오리진 유지.
const NOCOOKIE_HOST = "https://www.youtube-nocookie.com";

// 부모(F6 page.tsx)가 ref 로 잡아 citation 칩 클릭 시 호출하는 명령형 핸들.
export type YoutubePlayerHandle = {
  seekTo: (sec: number) => void;
};

type YoutubePlayerProps = {
  videoId: string;
  // 생성되는 iframe 의 접근성 title (onReady 시 주입).
  title: string;
  ref?: React.Ref<YoutubePlayerHandle>;
};

// API 스크립트는 페이지당 1회만 로드한다. window.YT 준비를 Promise 로 공유해
// 여러 플레이어가 같은 로드를 재사용한다. 로드 실패 시 캐시를 비워 재시도를 허용한다.
let apiReady: Promise<typeof YT> | null = null;

function loadYoutubeApi(): Promise<typeof YT> {
  if (apiReady) return apiReady;
  apiReady = new Promise((resolve, reject) => {
    if (window.YT?.Player) {
      resolve(window.YT);
      return;
    }
    const previous = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = () => {
      previous?.();
      if (window.YT) resolve(window.YT);
      else reject(new Error("YouTube IFrame API loaded but window.YT is absent"));
    };
    const tag = document.createElement("script");
    tag.src = YT_API_SRC;
    tag.onerror = () => reject(new Error("Failed to load YouTube IFrame API script"));
    document.head.appendChild(tag);
  });
  return apiReady;
}

export function YoutubePlayer({ videoId, title, ref }: YoutubePlayerProps) {
  const wrapperRef = useRef<HTMLDivElement>(null);
  const playerRef = useRef<YT.Player | null>(null);
  const readyRef = useRef(false);
  // ready 전에 videoId 가 바뀌면 onReady 시점에 최신 값으로 따라잡는다.
  // (갱신은 렌더가 아닌 아래 videoId effect 에서 — 렌더 중 ref 변경 금지)
  const latestVideoIdRef = useRef(videoId);

  useImperativeHandle(
    ref,
    () => ({
      seekTo: (sec: number) => {
        if (!readyRef.current || !playerRef.current) return;
        playerRef.current.seekTo(sec, true);
        playerRef.current.playVideo();
      },
    }),
    [],
  );

  // 생성은 마운트 시 1회. videoId 핫스왑은 아래 별도 effect 가 cueVideoById 로 처리한다.
  useEffect(() => {
    let cancelled = false;
    const wrapper = wrapperRef.current;
    if (!wrapper) return;

    // YT.Player 는 전달한 엘리먼트를 iframe 으로 치환하고 destroy() 는 그 iframe 을
    // 제거한다. JSX 의 ref div 를 직접 넘기면 StrictMode 재마운트 시 마운트 지점이
    // 사라지므로, effect 안에서 매번 새 host div 를 만들어 넘긴다.
    const host = document.createElement("div");
    wrapper.appendChild(host);

    loadYoutubeApi()
      .then((yt) => {
        if (cancelled) return;
        playerRef.current = new yt.Player(host, {
          videoId: latestVideoIdRef.current,
          host: NOCOOKIE_HOST,
          playerVars: { enablejsapi: 1 },
          events: {
            onReady: (event) => {
              if (cancelled) return;
              readyRef.current = true;
              event.target.getIframe().setAttribute("title", title);
              // ready 전에 videoId 가 바뀐 경우 최신 값으로 교체(재생 없이 cue).
              if (latestVideoIdRef.current !== videoId) {
                event.target.cueVideoById(latestVideoIdRef.current);
              }
            },
          },
        });
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        // 사일런트 실패 금지: 광고차단기·네트워크 등으로 API 로드 실패 시 명시적 기록.
        // 캐시를 비워 다음 마운트에서 재시도할 수 있게 한다.
        apiReady = null;
        console.error("YoutubePlayer: failed to initialize", error);
      });

    return () => {
      cancelled = true;
      readyRef.current = false;
      playerRef.current?.destroy();
      playerRef.current = null;
      wrapper.replaceChildren();
    };
    // 마운트 시 1회 생성. videoId/title 갱신은 아래 effect 와 onReady 가 처리한다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // videoId 핫스왑: App Router 는 /videos/[id] 간 이동 시 같은 인스턴스를 재사용해
  // videoId 만 바뀔 수 있다. cueVideoById 는 자동 재생 없이 영상만 교체(loadVideoById
  // 는 즉시 재생되어 현행 iframe 동작과 어긋남).
  useEffect(() => {
    latestVideoIdRef.current = videoId;
    if (readyRef.current && playerRef.current) {
      playerRef.current.cueVideoById(videoId);
    }
  }, [videoId]);

  return (
    <div
      ref={wrapperRef}
      className="aspect-video w-full overflow-hidden rounded-lg border [&>iframe]:h-full [&>iframe]:w-full"
    />
  );
}

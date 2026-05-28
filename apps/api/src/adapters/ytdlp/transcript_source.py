"""TranscriptSource 의 yt-dlp 구현 — 등록 단위에선 메타데이터(title·duration)만 추출.

책임은 둘로 나뉜다:
  1. info_fetcher: video_id → yt-dlp info dict (실제 YouTube 호출, 네트워크 경계)
  2. fetch_metadata: info dict → VideoMetadata 변환 + 누락 검증

info_fetcher 를 주입 가능하게 둬서 변환 로직을 네트워크 없이 단위 테스트한다.
자막 본문(segments·native_chapters) fetch 는 인덱싱 파이프라인 단위(#5)에서 추가한다.
"""

from collections.abc import Callable
from typing import Any

from yt_dlp import YoutubeDL

from ports.transcript_source import MetadataUnavailableError, VideoMetadata

InfoFetcher = Callable[[str], dict[str, Any]]

# 메타데이터만 필요하므로 다운로드·경고·플레이리스트 확장을 끈다.
_YDL_OPTS: dict[str, Any] = {
    "quiet": True,
    "no_warnings": True,
    "skip_download": True,
    "noplaylist": True,
}


def _ytdlp_extract_info(video_id: str) -> dict[str, Any]:
    url = f"https://www.youtube.com/watch?v={video_id}"
    with YoutubeDL(_YDL_OPTS) as ydl:
        # yt-dlp 가 타입 미선언이라 반환은 Any. 외부 Any 가 어댑터 밖으로 새지 않도록
        # 여기서 dict[str, Any] 로 명시 캐스팅한다.
        info: dict[str, Any] = ydl.extract_info(url, download=False)
    return info


class YtDlpTranscriptSource:
    def __init__(self, info_fetcher: InfoFetcher | None = None) -> None:
        self._fetch_info = info_fetcher or _ytdlp_extract_info

    def fetch_metadata(self, video_id: str) -> VideoMetadata:
        info = self._fetch_info(video_id)
        title = info.get("title")
        duration = info.get("duration")
        if not title or duration is None:  # 길이 미정(라이브/예정) 또는 제목 없음 → 등록 불가
            raise MetadataUnavailableError(video_id)
        return VideoMetadata(title=title, duration_sec=int(duration))

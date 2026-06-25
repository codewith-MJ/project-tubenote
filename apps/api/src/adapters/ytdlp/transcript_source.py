"""TranscriptSource 의 yt-dlp 구현 — 메타데이터(title·duration)·자막(Segment) 추출.

네트워크 경계를 주입 가능한 두 함수로 분리해 변환 로직을 네트워크 없이 단위 테스트한다:
  1. info_fetcher: video_id → yt-dlp info dict (자막 트랙 목록·메타데이터 포함)
  2. subtitle_fetcher: 자막 트랙 URL → json3 본문 텍스트

순수 변환부(트랙 선택 + json3 파싱)는 이 두 경계 바깥에서 fixture 로 검증한다.
"""

import json
from collections.abc import Callable
from typing import Any
from urllib.request import urlopen

from langsmith import traceable
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from domain.models import Segment
from ports.transcript_source import (
    MetadataUnavailableError,
    NoTranscriptError,
    PrivateVideoError,
    Transcript,
    VideoMetadata,
)

InfoFetcher = Callable[[str], dict[str, Any]]
SubtitleFetcher = Callable[[str], str]

# 메타데이터만 필요하므로 다운로드·경고·플레이리스트 확장을 끈다.
_YDL_OPTS: dict[str, Any] = {
    "quiet": True,
    "no_warnings": True,
    "skip_download": True,
    "noplaylist": True,
}

# 자막 트랙 선택 우선순위. 종류는 수동(제작자) > 자동 생성, 언어는 한국어 > 영어.
_KINDS: tuple[tuple[str, str], ...] = (("manual", "subtitles"), ("auto", "automatic_captions"))
_PREFERRED_LANGS: tuple[str, ...] = ("ko", "en")
_SUBTITLE_FORMAT = "json3"  # 결정적 파싱이 가장 쉬운 포맷(이벤트별 시작·길이·텍스트).
_HTTP_TIMEOUT_SEC = 30

# 비공개·지역제한 영상 판별 키워드. yt-dlp 가 ExtractorError·GeoRestrictedError 를
# DownloadError 로 변환해(extract_info) 메시지에 아래 문구를 싣는다. 메시지는 yt-dlp
# 버전 의존이라 좁게 매칭하고, 미일치 시 원예외를 전파한다(분류 못 한 영상은 기존대로
# 처리되지 사일런트 통과 없음).
_PRIVATE_VIDEO_MARKERS: tuple[str, ...] = ("Private video", "available in your country")


def _is_private_video(message: str) -> bool:
    """DownloadError 메시지가 비공개·지역제한을 가리키면 True."""
    return any(marker in message for marker in _PRIVATE_VIDEO_MARKERS)


def _ytdlp_extract_info(video_id: str) -> dict[str, Any]:
    url = f"https://www.youtube.com/watch?v={video_id}"
    with YoutubeDL(_YDL_OPTS) as ydl:
        # yt-dlp 가 타입 미선언이라 반환은 Any. 외부 Any 가 어댑터 밖으로 새지 않도록
        # 여기서 dict[str, Any] 로 명시 캐스팅한다.
        info: dict[str, Any] = ydl.extract_info(url, download=False)
    return info


def _http_get(url: str) -> str:
    # URL 은 yt-dlp 가 info dict 에 담아준 YouTube 자막 https 주소(사용자 입력 아님).
    with urlopen(url, timeout=_HTTP_TIMEOUT_SEC) as resp:
        body: bytes = resp.read()
    return body.decode("utf-8")


class YtDlpTranscriptSource:
    def __init__(
        self,
        info_fetcher: InfoFetcher | None = None,
        subtitle_fetcher: SubtitleFetcher | None = None,
    ) -> None:
        self._fetch_info = info_fetcher or _ytdlp_extract_info
        self._fetch_subtitle = subtitle_fetcher or _http_get

    def _fetch_info_classified(self, video_id: str) -> dict[str, Any]:
        """info 조회 — yt-dlp DownloadError 중 비공개·지역제한을 PrivateVideoError 로 분류한다.

        분류 못 한 DownloadError 는 원예외 그대로 전파(사일런트 금지). fetch_metadata·
        fetch_transcript 가 공유한다."""
        try:
            return self._fetch_info(video_id)
        except DownloadError as exc:
            if _is_private_video(str(exc)):
                raise PrivateVideoError(video_id) from exc
            raise

    def fetch_metadata(self, video_id: str) -> VideoMetadata:
        info = self._fetch_info_classified(video_id)
        title = info.get("title")
        duration = info.get("duration")
        if not title or duration is None:  # 길이 미정(라이브/예정) 또는 제목 없음 → 등록 불가
            raise MetadataUnavailableError(video_id)
        return VideoMetadata(title=title, duration_sec=int(duration))

    @traceable(run_type="tool", name="transcript_fetch")
    def fetch_transcript(self, video_id: str) -> Transcript:
        info = self._fetch_info_classified(video_id)
        track = _select_track(info)
        if track is None:  # 수동·자동 자막 트랙(json3) 모두 없음
            raise NoTranscriptError(video_id)
        kind, url = track
        segments = _parse_json3(self._fetch_subtitle(url))
        if not segments:  # 트랙은 있으나 본문이 비어 Segment 0개
            raise NoTranscriptError(video_id)
        return Transcript(kind=kind, segments=segments)


def _select_track(info: dict[str, Any]) -> tuple[str, str] | None:
    """우선순위(수동>자동, ko>en)로 json3 자막 트랙 URL 을 고른다. 없으면 None."""
    for kind, info_key in _KINDS:
        url = _pick_json3_url(info.get(info_key) or {})
        if url is not None:
            return kind, url
    return None


def _pick_json3_url(tracks: dict[str, list[dict[str, Any]]]) -> str | None:
    lang = _pick_lang(tracks)
    if lang is None:
        return None
    for fmt in tracks[lang]:
        if fmt.get("ext") == _SUBTITLE_FORMAT:
            return fmt.get("url")
    return None  # 선택 언어에 json3 포맷이 없으면 이 트랙은 포기(다음 종류로 폴백)


def _pick_lang(tracks: dict[str, list[dict[str, Any]]]) -> str | None:
    if not tracks:
        return None
    for lang in _PREFERRED_LANGS:  # 정확 매칭 우선(ko, en)
        if lang in tracks:
            return lang
    for lang in _PREFERRED_LANGS:  # 변종 매칭(en-orig, ko-KR 등)
        match = next((key for key in tracks if key.startswith(lang)), None)
        if match is not None:
            return match
    return next(iter(tracks))  # 선호 언어 없으면 첫 트랙


def _parse_json3(raw: str) -> list[Segment]:
    """json3 자막 본문을 Segment 목록으로 파싱. 타임스탬프는 초 단위 정수(루트 §6.2)."""
    events = json.loads(raw).get("events", [])
    segments: list[Segment] = []
    for event in events:
        segs = event.get("segs")
        if not segs:  # 윈도우 위치 지정만 하는 이벤트(자막 텍스트 없음)
            continue
        text = "".join(s.get("utf8", "") for s in segs).strip()
        if not text:  # 줄바꿈·공백뿐인 이벤트
            continue
        start_ms = event.get("tStartMs", 0)
        end_ms = start_ms + event.get("dDurationMs", 0)
        segments.append(Segment(start_sec=start_ms // 1000, end_sec=end_ms // 1000, text=text))
    return segments

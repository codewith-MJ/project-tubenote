"""YtDlpTranscriptSource.fetch_transcript 매핑·선택 계약 테스트 (Stage 1 transcript_fetch).

네트워크 미사용: info_fetcher(자막 트랙 목록)·subtitle_fetcher(json3 본문)를 주입해
트랙 선택 + json3 파싱이라는 순수 변환만 검증한다. 실제 YouTube 호출은 RUN_YTDLP_SMOKE=1
일 때만 도는 스모크 테스트로 분리.
"""

import json
import os

import pytest
from yt_dlp.utils import DownloadError

from adapters.ytdlp.transcript_source import YtDlpTranscriptSource
from domain.models import Segment
from ports.transcript_source import NoTranscriptError, PrivateVideoError, Transcript

# yt-dlp 비공개 영상 DownloadError 메시지 샘플(extractor/youtube/_video.py 경유, 네트워크 미사용).
_PRIVATE_MSG = "ERROR: [youtube] abc123: Private video. Sign in if you've been granted access"


def _json3(events: list[dict]) -> str:
    return json.dumps({"events": events})


def _track(*, ext: str = "json3", url: str = "u") -> list[dict]:
    return [{"ext": "vtt", "url": "u-vtt"}, {"ext": ext, "url": url}]


def _source(info: dict, subtitles: dict[str, str]) -> YtDlpTranscriptSource:
    return YtDlpTranscriptSource(
        info_fetcher=lambda _vid: info,
        subtitle_fetcher=lambda url: subtitles[url],
    )


def test_parses_json3_into_segments() -> None:
    info = {"subtitles": {"en": _track(url="u1")}}
    body = _json3(
        [
            {"tStartMs": 0, "dDurationMs": 1200, "segs": [{"utf8": "안녕"}, {"utf8": "하세요"}]},
            {"tStartMs": 1200, "dDurationMs": 800, "segs": [{"utf8": "\n"}]},  # 공백뿐 → 제외
            {"tStartMs": 2000, "dDurationMs": 3000, "segs": [{"utf8": "반갑습니다"}]},
            {"tStartMs": 5000, "dDurationMs": 1000},  # segs 없음(윈도우 이벤트) → 제외
        ]
    )

    transcript = _source(info, {"u1": body}).fetch_transcript("vid")

    assert transcript == Transcript(
        kind="manual",
        segments=[
            Segment(start_sec=0, end_sec=1, text="안녕하세요"),
            Segment(start_sec=2, end_sec=5, text="반갑습니다"),
        ],
    )


def test_prefers_manual_over_auto() -> None:
    info = {
        "subtitles": {"en": _track(url="manual-url")},
        "automatic_captions": {"en": _track(url="auto-url")},
    }
    body = _json3([{"tStartMs": 0, "dDurationMs": 1000, "segs": [{"utf8": "수동"}]}])

    transcript = _source(info, {"manual-url": body}).fetch_transcript("vid")

    assert transcript.kind == "manual"
    assert transcript.segments[0].text == "수동"


def test_falls_back_to_auto_when_no_manual() -> None:
    info = {"subtitles": {}, "automatic_captions": {"en": _track(url="auto-url")}}
    body = _json3([{"tStartMs": 0, "dDurationMs": 1000, "segs": [{"utf8": "자동"}]}])

    transcript = _source(info, {"auto-url": body}).fetch_transcript("vid")

    assert transcript.kind == "auto"
    assert transcript.segments[0].text == "자동"


def test_prefers_korean_then_english_lang() -> None:
    info = {"subtitles": {"ja": _track(url="ja"), "en": _track(url="en"), "ko": _track(url="ko")}}
    body = _json3([{"tStartMs": 0, "dDurationMs": 1000, "segs": [{"utf8": "한국어"}]}])

    transcript = _source(info, {"ko": body}).fetch_transcript("vid")

    assert transcript.segments[0].text == "한국어"


def test_uses_first_lang_when_no_preferred() -> None:
    info = {"subtitles": {"ja": _track(url="ja")}}
    body = _json3([{"tStartMs": 0, "dDurationMs": 1000, "segs": [{"utf8": "日本語"}]}])

    transcript = _source(info, {"ja": body}).fetch_transcript("vid")

    assert transcript.segments[0].text == "日本語"


def test_no_subtitles_at_all_raises_no_transcript() -> None:
    source = _source({"subtitles": {}, "automatic_captions": {}}, {})

    with pytest.raises(NoTranscriptError):
        source.fetch_transcript("vid")


def test_missing_subtitle_keys_raise_no_transcript() -> None:
    # info dict 에 자막 키 자체가 없는 경우(예: 비공개·삭제)도 명시적 실패.
    source = _source({}, {})

    with pytest.raises(NoTranscriptError):
        source.fetch_transcript("vid")


def test_track_present_but_empty_parse_raises_no_transcript() -> None:
    # 트랙 URL 은 있는데 본문이 윈도우 이벤트뿐이라 Segment 0개 → 자막 없음으로 취급.
    info = {"subtitles": {"en": _track(url="u")}}
    body = _json3([{"tStartMs": 0, "dDurationMs": 1000}])

    with pytest.raises(NoTranscriptError):
        _source(info, {"u": body}).fetch_transcript("vid")


def test_lang_without_json3_is_skipped_to_next_track() -> None:
    # 수동 자막에 json3 포맷이 없으면 그 트랙을 포기하고 자동 자막으로 넘어간다.
    info = {
        "subtitles": {"en": [{"ext": "vtt", "url": "vtt-only"}]},
        "automatic_captions": {"en": _track(url="auto-json3")},
    }
    body = _json3([{"tStartMs": 0, "dDurationMs": 1000, "segs": [{"utf8": "자동폴백"}]}])

    transcript = _source(info, {"auto-json3": body}).fetch_transcript("vid")

    assert transcript.kind == "auto"
    assert transcript.segments[0].text == "자동폴백"


def test_private_download_error_becomes_private_video() -> None:
    # 인덱싱 경로(fetch_transcript)에서도 비공개 영상은 PrivateVideoError 로 분류된다.
    def _raise(_vid: str):
        raise DownloadError(_PRIVATE_MSG)

    source = YtDlpTranscriptSource(info_fetcher=_raise, subtitle_fetcher=lambda _u: "")

    with pytest.raises(PrivateVideoError):
        source.fetch_transcript("vid")


@pytest.mark.skipif(
    os.environ.get("RUN_YTDLP_SMOKE") != "1",
    reason="실제 YouTube 호출 — RUN_YTDLP_SMOKE=1 일 때만 실행",
)
def test_real_youtube_smoke() -> None:
    transcript = YtDlpTranscriptSource().fetch_transcript("dQw4w9WgXcQ")

    assert transcript.kind in ("manual", "auto")
    assert len(transcript.segments) > 0
    assert all(s.end_sec >= s.start_sec for s in transcript.segments)

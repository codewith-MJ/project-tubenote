"""YtDlpTranscriptSource 매핑 계약 테스트.

yt-dlp 가 돌려준 info dict → VideoMetadata 변환 로직만 검증한다(네트워크 미사용).
info_fetcher 를 주입해 가짜 dict 를 넣는다. 실제 YouTube 호출은 RUN_YTDLP_SMOKE=1
일 때만 도는 스모크 테스트로 분리(매 push 마다 외부 의존을 때리지 않기 위함).
"""

import os

import pytest

from adapters.ytdlp.transcript_source import YtDlpTranscriptSource
from ports.transcript_source import MetadataUnavailableError, VideoMetadata


def test_maps_title_and_duration_from_info() -> None:
    source = YtDlpTranscriptSource(info_fetcher=lambda _vid: {"title": "제목", "duration": 215})

    assert source.fetch_metadata("dQw4w9WgXcQ") == VideoMetadata(title="제목", duration_sec=215)


def test_float_duration_is_normalized_to_int() -> None:
    # yt-dlp 가 duration 을 float(예: 600.0)로 줄 수 있어 int 로 정규화한다.
    source = YtDlpTranscriptSource(info_fetcher=lambda _vid: {"title": "t", "duration": 600.0})

    assert source.fetch_metadata("vid").duration_sec == 600


def test_missing_duration_raises_metadata_unavailable() -> None:
    # 라이브/공개예정 영상은 duration 이 None → 길이 판정 불가, 명시적 throw(사일런트 실패 금지).
    source = YtDlpTranscriptSource(info_fetcher=lambda _vid: {"title": "t", "duration": None})

    with pytest.raises(MetadataUnavailableError):
        source.fetch_metadata("vid")


def test_missing_title_raises_metadata_unavailable() -> None:
    source = YtDlpTranscriptSource(info_fetcher=lambda _vid: {"title": None, "duration": 100})

    with pytest.raises(MetadataUnavailableError):
        source.fetch_metadata("vid")


@pytest.mark.skipif(
    os.environ.get("RUN_YTDLP_SMOKE") != "1",
    reason="실제 YouTube 호출 — RUN_YTDLP_SMOKE=1 일 때만 실행",
)
def test_real_youtube_smoke() -> None:
    meta = YtDlpTranscriptSource().fetch_metadata("dQw4w9WgXcQ")

    assert meta.title
    assert meta.duration_sec > 0

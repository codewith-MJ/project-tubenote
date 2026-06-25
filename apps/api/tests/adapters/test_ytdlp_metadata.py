"""YtDlpTranscriptSource 매핑 계약 테스트.

yt-dlp 가 돌려준 info dict → VideoMetadata 변환 로직만 검증한다(네트워크 미사용).
info_fetcher 를 주입해 가짜 dict 를 넣는다. 실제 YouTube 호출은 RUN_YTDLP_SMOKE=1
일 때만 도는 스모크 테스트로 분리(매 push 마다 외부 의존을 때리지 않기 위함).
"""

import os

import pytest
from yt_dlp.utils import DownloadError

from adapters.ytdlp.transcript_source import YtDlpTranscriptSource, _is_private_video
from ports.transcript_source import (
    MetadataUnavailableError,
    PrivateVideoError,
    VideoMetadata,
)

# yt-dlp 2026.03.17 실제 런타임 메시지 샘플(extractor/youtube/_video.py 경유).
# 비공개: playabilityStatus.reason="Private video" + subreason, 지역제한: subreason
# "The uploader has not made this video available in your country.". 네트워크 미사용.
_PRIVATE_MSG = (
    "ERROR: [youtube] abc123: Private video. Sign in if you've been granted access to this video"
)
_GEO_MSG = (
    "ERROR: [youtube] abc123: The uploader has not made this video available in your country."
)
_TRANSIENT_MSG = "ERROR: [youtube] abc123: HTTP Error 503: Service Unavailable"


def _raising_info(message: str):
    def _fetch(_vid: str):
        raise DownloadError(message)

    return _fetch


def test_is_private_video_classifies_private_and_geo() -> None:
    assert _is_private_video(_PRIVATE_MSG) is True
    assert _is_private_video(_GEO_MSG) is True


def test_is_private_video_rejects_transient_error() -> None:
    # 분류 못 한 메시지는 False → 어댑터가 원예외를 전파(사일런트 통과 금지).
    assert _is_private_video(_TRANSIENT_MSG) is False


def test_private_download_error_becomes_private_video_in_metadata() -> None:
    source = YtDlpTranscriptSource(info_fetcher=_raising_info(_PRIVATE_MSG))

    with pytest.raises(PrivateVideoError):
        source.fetch_metadata("vid")


def test_geo_download_error_becomes_private_video_in_metadata() -> None:
    source = YtDlpTranscriptSource(info_fetcher=_raising_info(_GEO_MSG))

    with pytest.raises(PrivateVideoError):
        source.fetch_metadata("vid")


def test_unclassified_download_error_propagates_in_metadata() -> None:
    # 비공개·지역제한이 아니면 원예외(DownloadError) 그대로 전파한다.
    source = YtDlpTranscriptSource(info_fetcher=_raising_info(_TRANSIENT_MSG))

    with pytest.raises(DownloadError):
        source.fetch_metadata("vid")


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

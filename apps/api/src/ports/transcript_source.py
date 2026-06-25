"""영상 메타데이터·자막 조회 포트.

fetch_metadata: 등록 시 길이검사·videos row 생성에 필요한 title·duration_sec.
fetch_transcript: 인덱싱 Stage 1(transcript_fetch) — 자막을 Segment 목록으로 가져온다.
native chapter 는 Chapter 출처가 아니므로(ADR 0011, Phase 4 Marker용) 여기서 반환하지 않는다.
"""

from dataclasses import dataclass
from typing import Protocol

from domain.models import Segment


class MetadataUnavailableError(Exception):
    """등록에 필요한 메타데이터(title·duration)를 확정할 수 없음.

    라이브/공개예정 영상은 duration 이 미정(None)이라 90분 제한을 검증할 수 없다.
    길이를 모른 채 통과시키지 않고 명시적으로 거부한다(→ HTTP 422 metadata_unavailable).
    """

    def __init__(self, video_id: str) -> None:
        super().__init__(f"메타데이터를 확정할 수 없음: video_id={video_id!r}")
        self.video_id = video_id


class NoTranscriptError(Exception):
    """자막이 전혀 없는 영상 — 인덱싱 불가 (→ Job failed, error_code=no_transcript).

    수동·자동 자막 트랙이 모두 없거나, 트랙은 있으나 본문이 비어 Segment 0개인 경우 발생.
    Phase 1 은 STT 폴백이 없으므로(STT 는 Phase 5) 자막 부재는 명시적 실패로 처리한다.
    """

    def __init__(self, video_id: str) -> None:
        super().__init__(f"자막을 찾을 수 없음: video_id={video_id!r}")
        self.video_id = video_id


class PrivateVideoError(Exception):
    """비공개·지역제한 영상 — 자막 접근 불가.

    등록 경로(fetch_metadata)에서 발생 시 HTTP 403 private_video, 인덱싱 경로
    (fetch_transcript)에서 발생 시 Job failed(error_code=private_video)로 마감한다.
    재시도해도 동일하므로 retryable=False. 자막 부재(NoTranscriptError)와 달리 트랙
    조회 자체가 막힌 경우다.
    """

    def __init__(self, video_id: str) -> None:
        super().__init__(f"비공개·지역제한 영상: video_id={video_id!r}")
        self.video_id = video_id


@dataclass(frozen=True)
class VideoMetadata:
    title: str
    duration_sec: int


@dataclass(frozen=True)
class Transcript:
    """Stage 1 결과. kind 는 "manual"(제작자 업로드) | "auto"(YouTube 자동 생성).

    Phase 1 은 두 종류를 동일하게 사용한다(STT 폴백은 Phase 5). segments 는 start_sec 오름차순.
    """

    kind: str
    segments: list[Segment]


class TranscriptSource(Protocol):
    def fetch_metadata(self, video_id: str) -> VideoMetadata: ...
    def fetch_transcript(self, video_id: str) -> Transcript: ...

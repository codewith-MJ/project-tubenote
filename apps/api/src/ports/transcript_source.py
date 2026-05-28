"""영상 메타데이터 조회 포트.

이번 단위는 등록 시 길이검사·videos row 생성에 필요한 title·duration_sec 만 가져온다.
자막 본문(segments·kind·native_chapters) fetch 는 인덱싱 파이프라인 단위에서 별도 메서드로 추가한다.
"""

from dataclasses import dataclass
from typing import Protocol


class MetadataUnavailableError(Exception):
    """등록에 필요한 메타데이터(title·duration)를 확정할 수 없음.

    라이브/공개예정 영상은 duration 이 미정(None)이라 90분 제한을 검증할 수 없다.
    길이를 모른 채 통과시키지 않고 명시적으로 거부한다(→ HTTP 422 metadata_unavailable).
    """

    def __init__(self, video_id: str) -> None:
        super().__init__(f"메타데이터를 확정할 수 없음: video_id={video_id!r}")
        self.video_id = video_id


@dataclass(frozen=True)
class VideoMetadata:
    title: str
    duration_sec: int


class TranscriptSource(Protocol):
    def fetch_metadata(self, video_id: str) -> VideoMetadata: ...

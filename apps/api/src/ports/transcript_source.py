"""영상 메타데이터 조회 포트.

이번 단위는 등록 시 길이검사·videos row 생성에 필요한 title·duration_sec 만 가져온다.
자막 본문(segments·kind·native_chapters) fetch 는 인덱싱 파이프라인 단위에서 별도 메서드로 추가한다.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class VideoMetadata:
    title: str
    duration_sec: int


class TranscriptSource(Protocol):
    def fetch_metadata(self, video_id: str) -> VideoMetadata: ...

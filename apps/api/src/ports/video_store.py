"""글로벌 videos 테이블 접근 포트.

videos 는 글로벌(공개 읽기)이므로 어댑터는 service_role 로 RLS 를 우회해 쓴다(후속 단위).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class Video:
    video_id: str
    title: str
    duration_sec: int
    indexed_at: datetime | None  # None = 미인덱싱. not None 이면 인덱싱 완료.


class VideoStore(Protocol):
    def get(self, video_id: str) -> Video | None: ...
    def create(self, video_id: str, title: str, duration_sec: int) -> None: ...
    def mark_indexed(self, video_id: str) -> None: ...  # 인덱싱 완료 → indexed_at = now()

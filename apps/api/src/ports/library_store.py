"""사용자 라이브러리(users_videos) 접근 포트.

조회는 글로벌 videos 와 join 한 LibraryItem 단위로 반환한다. 라우터·서비스가 영상 메타
(title·indexed_at) 까지 한 번에 받아야 라이브러리 화면이 N+1 없이 그려지기 때문.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class LibraryItem:
    video_id: str
    title: str
    indexed_at: datetime | None  # 아직 인덱싱 미완료(pending|running) 영상도 라이브러리엔 보임
    added_at: datetime


class LibraryStore(Protocol):
    def add(self, user_id: str, video_id: str) -> bool:
        """사용자 라이브러리에 영상을 추가한다. 이미 있으면 무시(멱등).

        새로 추가했으면 True, 이미 있던 영상이면 False(등록 토스트 분기 신호).
        """
        ...

    def remove(self, user_id: str, video_id: str) -> bool:
        """사용자 라이브러리에서 영상을 제거한다. 없으면 무시(멱등).

        실제로 있던 영상을 지웠으면 True, 원래 없던 영상이면 False.
        글로벌 videos·ask_history 는 건드리지 않는다(users_videos 행만 삭제).
        """
        ...

    def list_for_user(self, user_id: str) -> list[LibraryItem]:
        """사용자가 담은 영상 목록. added_at DESC(최근에 담은 영상이 위)."""
        ...

    def contains(self, user_id: str, video_id: str) -> bool:
        """사용자가 해당 영상을 라이브러리에 담았는지. 소유권 확인 전용(목록 스캔보다 명시적·저렴)."""
        ...

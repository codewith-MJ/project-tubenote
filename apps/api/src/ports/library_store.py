"""사용자 라이브러리(users_videos) 접근 포트.

조회는 글로벌 videos 와 join 한 LibraryItem 단위로 반환한다. 라우터·서비스가 영상 메타
(title·indexed_at) 까지 한 번에 받아야 라이브러리 화면이 N+1 없이 그려지기 때문.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

# 라이브러리 항목의 사용자 노출 상태 SSOT. 포트·어댑터·API 스키마가 이 별칭을 공유한다.
LibraryStatus = Literal["ready", "indexing", "failed"]


@dataclass(frozen=True, slots=True)
class LibraryItem:
    video_id: str
    title: str
    indexed_at: datetime | None  # 아직 인덱싱 미완료(pending|running) 영상도 라이브러리엔 보임
    added_at: datetime
    status: LibraryStatus  # indexed_at + 최신 job 으로 도출(실패↔진행중 구분)
    # 최신 job 의 id(job 없으면 None). 프론트 전역 SSE 구독은 status="indexing" 일 때만 사용한다.
    job_id: str | None = None


class LibraryStore(Protocol):
    def add(self, user_id: str, video_id: str) -> bool:
        """사용자 라이브러리에 영상을 추가한다. 이미 있으면 무시(멱등).

        새로 추가했으면 True, 이미 있던 영상이면 False(등록 토스트 분기 신호).
        """
        ...

    def remove(self, user_id: str, video_id: str) -> bool:
        """사용자 라이브러리에서 영상을 제거한다. 없으면 무시(멱등).

        users_videos 행과 해당 사용자의 그 영상 ask_history 를 한 트랜잭션으로 함께 삭제한다
        ("내 라이브러리에서 제거 = 내 흔적 제거"). 전역 videos·다른 사용자 데이터·인덱싱은 유지.
        users_videos 행이 실제로 있었으면 True, 원래 없었으면 False(반환은 라이브러리 보유 기준).
        """
        ...

    def list_for_user(self, user_id: str) -> list[LibraryItem]:
        """사용자가 담은 영상 목록. added_at DESC(최근에 담은 영상이 위)."""
        ...

    def contains(self, user_id: str, video_id: str) -> bool:
        """사용자가 해당 영상을 라이브러리에 담았는지. 소유권 확인 전용(목록 스캔보다 명시적·저렴)."""
        ...

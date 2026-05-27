"""사용자 라이브러리(users_videos) 접근 포트.

이번 단위는 add 만 필요. 라이브러리 목록 조회·제거(GET/DELETE /videos)는 후속 단위에서 추가한다.
"""

from typing import Protocol


class LibraryStore(Protocol):
    def add(self, user_id: str, video_id: str) -> None:
        """사용자 라이브러리에 영상을 추가한다. 이미 있으면 무시(멱등)."""
        ...

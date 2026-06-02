"""chapters 테이블 접근 포트 — chapter_split(Stage 2) 산출 저장.

chapters 는 글로벌(공개 읽기)이므로 어댑터는 service_role 로 RLS 를 우회해 쓴다.
이번 슬라이스(#5)는 단순 insert 만 — 같은 영상에 chapter_split 이 두 번 도는 경로가
닫혀 있어 멱등(replace/upsert)이 불필요하다. 단계별 재시도가 들어오는 #6 에서 도입한다.
"""

from typing import Protocol

from domain.models import Chapter


class ChapterStore(Protocol):
    def insert_all(self, video_id: str, chapters: list[Chapter]) -> None: ...

    def list_for_video(self, video_id: str) -> list[Chapter]: ...

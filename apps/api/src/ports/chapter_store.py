"""chapters 테이블 접근 포트 — chapter_split(Stage 2) 산출 저장.

chapters 는 글로벌(공개 읽기)이므로 어댑터는 service_role 로 RLS 를 우회해 쓴다.
insert_all 은 단순 insert 다. 재인덱싱(장애 복구) 시 run_indexing 이 기존 목차가 있으면
재사용하고 insert 를 건너뛰므로, 같은 영상에 insert 가 두 번 도는 경로가 없어 멱등
(replace/upsert)이 불필요하다. 완료 영상 강제 재처리(force, 목차부터 재생성)는 Phase 2
에서 다룬다(ROADMAP Deferred).
"""

from typing import Protocol

from domain.models import Chapter


class ChapterStore(Protocol):
    def insert_all(self, video_id: str, chapters: list[Chapter]) -> None: ...

    def list_for_video(self, video_id: str) -> list[Chapter]: ...

"""indexing_jobs 접근 포트 + 동시 인덱싱 충돌 신호.

find_running_by_video 는 타 사용자의 진행 중 job 도 조회해야 하므로(202 공유),
어댑터는 service_role 로 RLS(user_id = auth.uid())를 우회한다(후속 단위).
"""

from dataclasses import dataclass
from typing import Protocol


class ActiveJobExists(Exception):
    """동일 video_id 에 이미 진행 중(pending|running) job 이 있어 create 가 거부됨.

    Postgres 어댑터가 부분 UNIQUE 인덱스 충돌(IntegrityError)을 이 예외로 변환한다(후속 단위).
    서비스는 이를 받아 find_running_by_video 재조회 후 202(공유) 흐름으로 전환한다.
    """

    def __init__(self, video_id: str) -> None:
        super().__init__(f"이미 진행 중인 indexing job 존재: video_id={video_id!r}")
        self.video_id = video_id


@dataclass(frozen=True)
class IndexingJob:
    job_id: str
    video_id: str
    user_id: str
    status: str  # pending | running | completed | failed (CONTEXT)
    # 진행 상태 (GET /jobs·SSE 가 읽음). create·find_running 은 기본값으로도 충분.
    stage: str | None = None  # 현재 Stage 명(transcript_fetch 등), 대기 중 None
    stage_index: int = 0  # 1-based, 대기 중 0
    total_stages: int | None = None
    error: dict[str, object] | None = None  # 실패 시 {error_code, message, retryable}


class JobStore(Protocol):
    def find_running_by_video(self, video_id: str) -> IndexingJob | None: ...
    def find_latest_by_video(self, video_id: str) -> IndexingJob | None: ...
    def create(self, user_id: str, video_id: str, total_stages: int) -> IndexingJob: ...
    def get(self, job_id: str) -> IndexingJob | None: ...
    def start_stage(self, job_id: str, stage: str, stage_index: int) -> None: ...
    def mark_completed(self, job_id: str) -> None: ...
    def mark_failed(self, job_id: str, error_code: str, message: str, retryable: bool) -> None: ...

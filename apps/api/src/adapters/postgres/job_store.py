"""JobStore 의 Postgres 구현 — indexing_jobs.

find_running_by_video 는 타 사용자의 진행 중 job 도 봐야 하므로(202 공유) service_role
(=postgres 직접 연결)로 RLS 를 우회한다. 부분 UNIQUE 인덱스(indexing_jobs_active_video_uq)
충돌만 ActiveJobExists 로 변환하고, 다른 무결성 위반(FK 등)은 그대로 전파한다.
"""

from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from ports.job_store import ActiveJobExists, IndexingJob

# 부분 UNIQUE 인덱스 명 (마이그레이션과 일치). 동시 등록 충돌만 골라내는 식별자.
_ACTIVE_JOB_INDEX = "indexing_jobs_active_video_uq"

_RETURNING_COLS = "job_id, video_id, user_id, status"


def _is_active_job_conflict(exc: IntegrityError) -> bool:
    diag = getattr(exc.orig, "diag", None)
    return diag is not None and diag.constraint_name == _ACTIVE_JOB_INDEX


def _to_job(row: object) -> IndexingJob:
    # job_id·user_id 는 DB uuid → 포트 계약(str)에 맞춰 변환.
    return IndexingJob(
        job_id=str(row.job_id),  # type: ignore[attr-defined]
        video_id=row.video_id,  # type: ignore[attr-defined]
        user_id=str(row.user_id),  # type: ignore[attr-defined]
        status=row.status,  # type: ignore[attr-defined]
    )


class PostgresJobStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def find_running_by_video(self, video_id: str) -> IndexingJob | None:
        # 부분 UNIQUE 인덱스가 active job 을 영상당 최대 1개로 보장 → one_or_none.
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    f"select {_RETURNING_COLS} from indexing_jobs "
                    "where video_id = :vid and status in ('pending', 'running')"
                ),
                {"vid": video_id},
            ).one_or_none()
        return None if row is None else _to_job(row)

    def create(self, user_id: str, video_id: str, total_stages: int) -> IndexingJob:
        try:
            with self._engine.begin() as conn:
                row = conn.execute(
                    text(
                        "insert into indexing_jobs (user_id, video_id, total_stages) "
                        f"values (:uid, :vid, :ts) returning {_RETURNING_COLS}"
                    ),
                    {"uid": user_id, "vid": video_id, "ts": total_stages},
                ).one()
        except IntegrityError as exc:
            if _is_active_job_conflict(exc):
                raise ActiveJobExists(video_id) from exc
            raise  # 다른 무결성 위반(FK 등)은 삼키지 않고 전파.
        return _to_job(row)

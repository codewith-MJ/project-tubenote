"""JobStore 의 Postgres 구현 — indexing_jobs.

find_running_by_video 는 타 사용자의 진행 중 job 도 봐야 하므로(202 공유) service_role
(=postgres 직접 연결)로 RLS 를 우회한다. 부분 UNIQUE 인덱스(indexing_jobs_active_video_uq)
충돌만 ActiveJobExists 로 변환하고, 다른 무결성 위반(FK 등)은 그대로 전파한다.
"""

import json

from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from ports.job_store import ActiveJobExists, IndexingJob

# 부분 UNIQUE 인덱스 명 (마이그레이션과 일치). 동시 등록 충돌만 골라내는 식별자.
_ACTIVE_JOB_INDEX = "indexing_jobs_active_video_uq"

_RETURNING_COLS = "job_id, video_id, user_id, status, stage, stage_index, total_stages, error"


def _is_active_job_conflict(exc: IntegrityError) -> bool:
    diag = getattr(exc.orig, "diag", None)
    return diag is not None and diag.constraint_name == _ACTIVE_JOB_INDEX


def _to_job(row: object) -> IndexingJob:
    # job_id·user_id 는 DB uuid → 포트 계약(str)에 맞춰 변환. error 는 jsonb → dict.
    return IndexingJob(
        job_id=str(row.job_id),  # type: ignore[attr-defined]
        video_id=row.video_id,  # type: ignore[attr-defined]
        user_id=str(row.user_id),  # type: ignore[attr-defined]
        status=row.status,  # type: ignore[attr-defined]
        stage=row.stage,  # type: ignore[attr-defined]
        stage_index=row.stage_index,  # type: ignore[attr-defined]
        total_stages=row.total_stages,  # type: ignore[attr-defined]
        error=row.error,  # type: ignore[attr-defined]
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

    def find_latest_by_video(self, video_id: str) -> IndexingJob | None:
        # 상태 무관 최신 1개. 새로고침·재방문 시 완료·실패 표시 복구용
        # (find_running 은 active 만 봐서 종료된 job 을 놓침).
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    f"select {_RETURNING_COLS} from indexing_jobs "
                    "where video_id = :vid order by created_at desc limit 1"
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

    def get(self, job_id: str) -> IndexingJob | None:
        with self._engine.connect() as conn:
            row = conn.execute(
                text(f"select {_RETURNING_COLS} from indexing_jobs where job_id = :jid"),
                {"jid": job_id},
            ).one_or_none()
        return None if row is None else _to_job(row)

    def start_stage(self, job_id: str, stage: str, stage_index: int) -> None:
        # 첫 Stage 진입에서 pending → running. 이후 Stage 는 stage/stage_index 만 갱신.
        self._update(
            "status = 'running', stage = :stage, stage_index = :idx",
            {"jid": job_id, "stage": stage, "idx": stage_index},
        )

    def mark_completed(self, job_id: str) -> None:
        self._update("status = 'completed'", {"jid": job_id})

    def mark_failed(self, job_id: str, error_code: str, message: str, retryable: bool) -> None:
        error = json.dumps({"error_code": error_code, "message": message, "retryable": retryable})
        self._update(
            "status = 'failed', error = cast(:error as jsonb)",
            {"jid": job_id, "error": error},
        )

    def _update(self, set_clause: str, params: dict[str, object]) -> None:
        # set_clause 는 항상 이 모듈 내부 리터럴(사용자 입력 아님) → 주입 위험 없음.
        # updated_at 은 트리거 없이 상태 전이마다 애플리케이션이 갱신(마이그레이션 주석).
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    f"update indexing_jobs set {set_clause}, updated_at = now() "
                    "where job_id = :jid"
                ),
                params,
            )

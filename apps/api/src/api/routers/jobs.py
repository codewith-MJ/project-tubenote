"""GET /jobs/{job_id} — 인덱싱 진행 상태 단건 조회.

소유자 검사 없음: 한 영상의 진행 중 job 은 1개라 여러 사용자가 같은 job_id 를 공유한다
(202, User Story 14). job_id 는 서버 생성 UUID 라 등록한 사용자만 받는다 — Phase 1 에선
이 점유를 인가로 본다. 스트림(SSE)은 후속 단위에서 같은 라우터에 추가.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status

from api.auth.dependencies import get_current_user
from api.dependencies import get_job_store
from api.schemas.jobs import JobStatusResponse
from ports.job_store import JobStore

router = APIRouter()


@router.get("/jobs/{job_id}", response_model=JobStatusResponse)
def get_job_status(
    job_id: str,
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    job_store: Annotated[JobStore, Depends(get_job_store)],
) -> JobStatusResponse:
    job = job_store.get(job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "job_not_found", "message": "Job not found.", "retryable": False},
        )
    return JobStatusResponse(
        status=job.status,
        stage=job.stage,
        stage_index=job.stage_index,
        total_stages=job.total_stages,
        error=job.error,
    )

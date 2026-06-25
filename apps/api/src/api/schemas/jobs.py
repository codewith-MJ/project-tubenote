"""GET /jobs/{job_id} 응답 스키마 (PRD §API Contracts)."""

from pydantic import BaseModel


class JobStatusResponse(BaseModel):
    status: str  # pending | running | completed | failed
    stage: str | None  # 현재 Stage 명, 대기 중 null
    stage_index: int  # 1-based, 대기 중 0
    total_stages: int | None
    error: dict[str, object] | None  # 실패 시 {error_code, message, retryable}

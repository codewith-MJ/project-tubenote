"""POST·GET /videos 요청·응답 스키마 (Pydantic)."""

from datetime import datetime

from pydantic import BaseModel

from ports.library_store import LibraryStatus


class RegisterVideoRequest(BaseModel):
    url: str


class RegisterVideoResponse(BaseModel):
    video_id: str
    job_id: str | None  # already_indexed=True 면 null
    already_indexed: bool
    already_indexing: bool
    # 토스트 분기는 200(already_indexed)에서만 의미가 있으나, 201/202에도 정확한 값이 실린다.
    newly_added: bool


class LibraryItemResponse(BaseModel):
    video_id: str
    title: str
    indexed_at: datetime | None  # 미인덱싱 영상도 라이브러리에 보임
    added_at: datetime
    status: LibraryStatus  # indexed_at + 최신 job 으로 도출(실패↔진행중 구분)
    # 최신 job id. 진행 중 항목의 전역 SSE 구독에 쓰인다(job 없으면 null)
    job_id: str | None = None


class ChapterResponse(BaseModel):
    chapter_index: int
    title: str
    start_sec: int
    end_sec: int


class VideoJobInfo(BaseModel):
    """상세 응답에 실리는 최신 indexing job 요약. job_id 는 프론트 SSE 구독에 쓰인다."""

    job_id: str
    status: str  # pending | running | completed | failed
    stage: str | None  # 현재 Stage 명, 대기 중 null
    stage_index: int  # 1-based, 대기 중 0
    total_stages: int | None
    error: dict[str, object] | None  # 실패 시 {error_code, message, retryable}


class VideoDetailResponse(BaseModel):
    video_id: str
    title: str
    duration_sec: int
    indexed_at: datetime | None  # 인덱싱 미완료 영상은 null (Phase 1 슬라이스)
    chapters: list[ChapterResponse]  # 완료 시 chapter_split 산출 목차, 그 전엔 []
    job: VideoJobInfo | None  # 최신 indexing job. 인덱싱 기록 없으면 null

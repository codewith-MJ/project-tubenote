"""POST·GET /videos 요청·응답 스키마 (Pydantic)."""

from datetime import datetime

from pydantic import BaseModel


class RegisterVideoRequest(BaseModel):
    url: str


class RegisterVideoResponse(BaseModel):
    video_id: str
    job_id: str | None  # already_indexed=True 면 null
    already_indexed: bool
    already_indexing: bool


class LibraryItemResponse(BaseModel):
    video_id: str
    title: str
    indexed_at: datetime | None  # 미인덱싱 영상도 라이브러리에 보임
    added_at: datetime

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


class ChapterResponse(BaseModel):
    chapter_index: int
    title: str
    start_sec: int
    end_sec: int


class VideoDetailResponse(BaseModel):
    video_id: str
    title: str
    duration_sec: int
    indexed_at: datetime | None  # 인덱싱 미완료 영상은 null (Phase 1 슬라이스)
    chapters: list[ChapterResponse]  # 본 슬라이스에선 항상 [] — chapter_split Stage 도입 전

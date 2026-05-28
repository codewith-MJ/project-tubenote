"""POST /videos 요청·응답 스키마 (Pydantic)."""

from pydantic import BaseModel


class RegisterVideoRequest(BaseModel):
    url: str


class RegisterVideoResponse(BaseModel):
    video_id: str
    job_id: str | None  # already_indexed=True 면 null
    already_indexed: bool
    already_indexing: bool

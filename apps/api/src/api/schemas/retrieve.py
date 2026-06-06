"""POST /retrieve 요청·응답 스키마 (Pydantic).

내부 디버그 전용 엔드포인트(#7 에서 잠금 예정). dense+sparse 융합 결과를 원점수와 함께
그대로 노출해 retrieve 품질을 눈으로 확인하기 위한 것이다.
"""

from pydantic import BaseModel

from application.retrieve_service import FACTUAL_RETRIEVE_TOP_K
from ports.vector_store import Source


class RetrieveRequest(BaseModel):
    video_id: str
    query: str
    top_k: int = FACTUAL_RETRIEVE_TOP_K
    source: Source = "caption"  # 이번 슬라이스는 caption 만 적재(ADR 0003)


class RetrieveResultItem(BaseModel):
    """융합 결과 1건. dense_score/sparse_score 는 각 인덱스 원점수(미등장 시 null),
    score 는 RRF 총점. payload(text·시각·목차)는 dense 미등장 sparse-only chunk 면 null."""

    chunk_id: str
    score: float
    dense_score: float | None
    sparse_score: float | None
    text: str | None
    start_sec: int | None
    end_sec: int | None
    chapter_index: int | None

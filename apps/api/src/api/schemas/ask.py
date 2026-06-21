"""POST /ask 요청 스키마 + GET /ask/history 응답 스키마 (Pydantic).

POST /ask 응답은 JSON 본문이 아니라 text/event-stream 이라 응답 스키마를 두지 않는다
(delta/done/error 프레임은 라우터가 직렬화). GET /ask/history 는 일반 JSON 이라 응답 모델을 둔다.
"""

from datetime import datetime

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    video_id: str
    query: str = Field(min_length=1)  # 빈 질의는 검색·생성 대상이 아님 → 422


class AskHistoryItem(BaseModel):
    """저장된 Ask 1건. 목록이 답변 전문·근거까지 담아 재진입 시 그대로 다시 보여준다."""

    ask_id: str
    query: str
    answer: str | None  # 인프라오류 시 None
    citations: list[dict[str, object]] | None  # 성공 외 None
    route: str | None  # 인프라오류 시 None
    latency_ms: int
    error_code: str | None  # None=성공
    created_at: datetime


class AskHistoryPageResponse(BaseModel):
    """GET /ask/history 응답 한 묶음. items 는 최신순(created_at DESC).

    next_cursor 가 null 이면 더 이어질 기록이 없다(마지막 묶음). 값이 있으면 다음 묶음 요청 시
    그대로 cursor 쿼리 파라미터로 돌려보낸다(불투명 토큰 — 클라이언트는 내부 구조를 알 필요 없음).
    """

    items: list[AskHistoryItem]
    next_cursor: str | None

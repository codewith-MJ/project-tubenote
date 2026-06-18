"""GET /ask/history — 저장된 Ask 기록 목록 조회.

ask.py 는 SSE 스트리밍 전용이라, 일반 JSON 목록 조회는 여기로 분리한다. 영상 진입 시 1회
호출해 과거 질문·답변을 다시 보여주는 용도 — 답변 전문·근거까지 항목에 담는다(단건 조회
엔드포인트를 두지 않으므로 목록이 재진입 시 답변을 보는 유일한 경로). 소유권은 service_role
어댑터의 WHERE user_id 로 격리한다(RLS 우회 쓰기와 대칭).
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from api.auth.dependencies import get_current_user
from api.dependencies import get_ask_history_store
from api.schemas.ask import AskHistoryItem
from ports.ask_history_store import AskHistoryStore

router = APIRouter()

_DEFAULT_LIMIT = 20
_MAX_LIMIT = 100


@router.get("/ask/history", response_model=list[AskHistoryItem])
def list_ask_history(
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    history_store: Annotated[AskHistoryStore, Depends(get_ask_history_store)],
    video_id: Annotated[str, Query(min_length=1)],
    limit: Annotated[int, Query(ge=1, le=_MAX_LIMIT)] = _DEFAULT_LIMIT,
) -> list[AskHistoryItem]:
    records = history_store.list_by_video(user["sub"], video_id, limit)
    items: list[AskHistoryItem] = []
    for record in records:
        if record.created_at is None:  # 조회 row 엔 항상 DB now() 가 있음 — 방어적 가드
            raise RuntimeError(f"ask_history row {record.ask_id} 에 created_at 누락")
        items.append(
            AskHistoryItem(
                ask_id=record.ask_id,
                query=record.query,
                answer=record.answer,
                citations=record.citations,
                route=record.route,
                latency_ms=record.latency_ms,
                error_code=record.error_code,
                created_at=record.created_at,
            )
        )
    return items

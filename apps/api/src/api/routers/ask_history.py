"""GET /ask/history — 저장된 Ask 기록 목록 조회.

ask.py 는 SSE 스트리밍 전용이라, 일반 JSON 목록 조회는 여기로 분리한다. 영상 진입 시 1회
호출해 과거 질문·답변을 다시 보여주는 용도 — 답변 전문·근거까지 항목에 담는다(단건 조회
엔드포인트를 두지 않으므로 목록이 재진입 시 답변을 보는 유일한 경로). 소유권은 service_role
어댑터의 WHERE user_id 로 격리한다(RLS 우회 쓰기와 대칭).
"""

import base64
import json
import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from api.auth.dependencies import get_current_user
from api.dependencies import get_ask_history_store
from api.schemas.ask import AskHistoryItem, AskHistoryPageResponse
from ports.ask_history_store import AskHistoryCursor, AskHistoryStore

router = APIRouter()

_DEFAULT_LIMIT = 20
_MAX_LIMIT = 100


def _encode_cursor(cursor: AskHistoryCursor) -> str:
    """(created_at, ask_id)를 URL 안전 base64 불투명 토큰으로 포장한다."""
    raw = json.dumps({"c": cursor.created_at.isoformat(), "a": cursor.ask_id})
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode_cursor(token: str) -> AskHistoryCursor:
    """cursor 토큰을 (created_at, ask_id)로 되돌린다.

    base64·JSON·시각·UUID 중 어느 단계든 어긋나면 422 로 명시 거부한다(조용히 첫 페이지로
    떨어뜨리지 않음 — 클라이언트 버그를 숨기지 않고, UUID 검증으로 DB cast 단계 500 도 차단).
    """
    try:
        payload = json.loads(base64.urlsafe_b64decode(token.encode()))
        created_at = datetime.fromisoformat(payload["c"])
        ask_id = str(uuid.UUID(payload["a"]))
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="유효하지 않은 cursor 입니다") from exc
    return AskHistoryCursor(created_at=created_at, ask_id=ask_id)


@router.get("/ask/history", response_model=AskHistoryPageResponse)
def list_ask_history(
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    history_store: Annotated[AskHistoryStore, Depends(get_ask_history_store)],
    video_id: Annotated[str, Query(min_length=1)],
    limit: Annotated[int, Query(ge=1, le=_MAX_LIMIT)] = _DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query()] = None,
) -> AskHistoryPageResponse:
    before = _decode_cursor(cursor) if cursor else None
    page = history_store.list_by_video(user["sub"], video_id, limit, before)
    items: list[AskHistoryItem] = []
    for record in page.records:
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
    next_cursor = _encode_cursor(page.next_cursor) if page.next_cursor else None
    return AskHistoryPageResponse(items=items, next_cursor=next_cursor)

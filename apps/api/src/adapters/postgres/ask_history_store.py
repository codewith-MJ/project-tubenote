"""AskHistoryStore 의 Postgres 구현 — ask_history.

쓰기는 service_role(=postgres 직접 연결)로 RLS(ask_history_owner SELECT)를 우회한다 — 저장은
신뢰된 백엔드만 수행하고 클라이언트는 읽기만 하기 때문(videos/chapters 와 동일). citations 는
jsonb 컬럼이라 json.dumps 후 cast 해 넣는다(job_store 의 error jsonb 패턴과 동형).
"""

import json

from sqlalchemy import Engine, text

from ports.ask_history_store import AskHistoryCursor, AskHistoryPage, AskHistoryRecord

_INSERT = (
    "insert into ask_history "
    "(ask_id, user_id, video_id, query, answer, citations, route, latency_ms, error_code, "
    "original_route, fallback_used) "
    "values (:ask_id, :user_id, :video_id, :query, :answer, cast(:citations as jsonb), "
    ":route, :latency_ms, :error_code, :original_route, :fallback_used)"
)

# keyset 페이지네이션: (created_at, ask_id) DESC 정렬, has_more 판정용으로 limit+1 건을 가져온다.
# ask_history_user_video_created_ask_idx 가 필터·정렬을 그대로 커버.
_LIST_SELECT = (
    "select ask_id, user_id, video_id, query, answer, citations, route, "
    "latency_ms, error_code, created_at, original_route, fallback_used "
    "from ask_history "
    "where user_id = :user_id and video_id = :video_id "
)
_LIST_ORDER_LIMIT = "order by created_at desc, ask_id desc limit :limit_plus_one"

_LIST_BY_VIDEO_FIRST = _LIST_SELECT + _LIST_ORDER_LIMIT
# 커서보다 과거(=DESC 기준 튜플이 더 작은) 행만. ask_id 컬럼이 uuid 라 바인딩값을 cast.
_LIST_BY_VIDEO_AFTER = (
    _LIST_SELECT
    + "and (created_at, ask_id) < (:before_created_at, cast(:before_ask_id as uuid)) "
    + _LIST_ORDER_LIMIT
)


class PostgresAskHistoryStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def save(self, record: AskHistoryRecord) -> None:
        # citations 가 None 이면 cast(null as jsonb) → SQL NULL. 그 외엔 직렬화한 JSON 문자열을 캐스팅.
        citations = None if record.citations is None else json.dumps(record.citations)
        with self._engine.begin() as conn:
            conn.execute(
                text(_INSERT),
                {
                    "ask_id": record.ask_id,
                    "user_id": record.user_id,
                    "video_id": record.video_id,
                    "query": record.query,
                    "answer": record.answer,
                    "citations": citations,
                    "route": record.route,
                    "latency_ms": record.latency_ms,
                    "error_code": record.error_code,
                    "original_route": record.original_route,
                    "fallback_used": record.fallback_used,
                },
            )

    def list_by_video(
        self,
        user_id: str,
        video_id: str,
        limit: int,
        before: AskHistoryCursor | None = None,
    ) -> AskHistoryPage:
        params: dict[str, object] = {
            "user_id": user_id,
            "video_id": video_id,
            "limit_plus_one": limit + 1,  # 1건 더 가져와 다음 묶음 존재 여부(has_more)를 판정
        }
        if before is None:
            sql = _LIST_BY_VIDEO_FIRST
        else:
            sql = _LIST_BY_VIDEO_AFTER
            params["before_created_at"] = before.created_at
            params["before_ask_id"] = before.ask_id
        with self._engine.connect() as conn:
            rows = conn.execute(text(sql), params).all()

        has_more = len(rows) > limit
        page_rows = rows[:limit]
        # next_cursor 는 매핑된 record(Optional created_at)가 아니라 DB row 원본(NOT NULL)에서 만든다.
        next_cursor = (
            AskHistoryCursor(created_at=page_rows[-1].created_at, ask_id=str(page_rows[-1].ask_id))
            if has_more
            else None
        )
        # uuid 컬럼(ask_id/user_id)은 UUID 객체로 와 str 로 정규화. citations jsonb 는 이미 list/dict.
        records = [
            AskHistoryRecord(
                ask_id=str(row.ask_id),
                user_id=str(row.user_id),
                video_id=row.video_id,
                query=row.query,
                answer=row.answer,
                citations=row.citations,
                route=row.route,
                latency_ms=row.latency_ms,
                error_code=row.error_code,
                created_at=row.created_at,
                original_route=row.original_route,
                fallback_used=row.fallback_used,
            )
            for row in page_rows
        ]
        return AskHistoryPage(records=records, next_cursor=next_cursor)

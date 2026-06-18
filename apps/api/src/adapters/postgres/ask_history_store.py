"""AskHistoryStore 의 Postgres 구현 — ask_history.

쓰기는 service_role(=postgres 직접 연결)로 RLS(ask_history_owner SELECT)를 우회한다 — 저장은
신뢰된 백엔드만 수행하고 클라이언트는 읽기만 하기 때문(videos/chapters 와 동일). citations 는
jsonb 컬럼이라 json.dumps 후 cast 해 넣는다(job_store 의 error jsonb 패턴과 동형).
"""

import json

from sqlalchemy import Engine, text

from ports.ask_history_store import AskHistoryRecord

_INSERT = (
    "insert into ask_history "
    "(ask_id, user_id, video_id, query, answer, citations, route, latency_ms, error_code) "
    "values (:ask_id, :user_id, :video_id, :query, :answer, cast(:citations as jsonb), "
    ":route, :latency_ms, :error_code)"
)

# user_id + video_id + created_at desc 는 ask_history_user_video_created_idx 가 그대로 커버.
_LIST_BY_VIDEO = (
    "select ask_id, user_id, video_id, query, answer, citations, route, "
    "latency_ms, error_code, created_at "
    "from ask_history "
    "where user_id = :user_id and video_id = :video_id "
    "order by created_at desc "
    "limit :limit"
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
                },
            )

    def list_by_video(self, user_id: str, video_id: str, limit: int) -> list[AskHistoryRecord]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(_LIST_BY_VIDEO),
                {"user_id": user_id, "video_id": video_id, "limit": limit},
            ).all()
        # uuid 컬럼(ask_id/user_id)은 UUID 객체로 와 str 로 정규화. citations jsonb 는 이미 list/dict.
        return [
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
            )
            for row in rows
        ]

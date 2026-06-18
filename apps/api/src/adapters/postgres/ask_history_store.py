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

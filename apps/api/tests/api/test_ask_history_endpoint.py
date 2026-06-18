"""GET /ask/history 라우터 — 경량 TestClient + fake store.

목록 조회가 본인·해당 영상 기록만 답변 전문·근거 포함으로 반환하고, video_id 필수·limit
범위(1~100)를 FastAPI 검증에 위임하는 계약만 본다(영속화는 fake, 실 DB 미사용).
"""

from collections.abc import Callable
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from api.dependencies import get_ask_history_store
from api.main import create_app
from ports.ask_history_store import AskHistoryRecord

VIDEO_ID = "dQw4w9WgXcQ"
_CREATED_AT = datetime(2026, 6, 18, 11, 0, tzinfo=UTC)
_CITATIONS = [{"chunk_id": "c1", "quote": "인용", "anchor_sec": 18}]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class _FakeAskHistoryStore:
    """list_by_video 만 사용하는 더블 — user_id·video_id·limit 필터를 인메모리로 모사."""

    def __init__(self, records: list[AskHistoryRecord]) -> None:
        self._records = records
        self.calls: list[tuple[str, str, int]] = []

    def save(self, record: AskHistoryRecord) -> None:  # pragma: no cover - 본 라우터 미사용
        raise NotImplementedError

    def list_by_video(self, user_id: str, video_id: str, limit: int) -> list[AskHistoryRecord]:
        self.calls.append((user_id, video_id, limit))
        matched = [r for r in self._records if r.user_id == user_id and r.video_id == video_id]
        return matched[:limit]


def _build_client(store: _FakeAskHistoryStore) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_ask_history_store] = lambda: store
    return TestClient(app)


def _record(ask_id: str, user_id: str) -> AskHistoryRecord:
    return AskHistoryRecord(
        ask_id=ask_id,
        user_id=user_id,
        video_id=VIDEO_ID,
        query="질문",
        answer="답변",
        citations=_CITATIONS,
        route="factual",
        latency_ms=42,
        error_code=None,
        created_at=_CREATED_AT,
    )


def test_list_ask_history_returns_caller_items_with_full_fields(
    token_factory: Callable[..., str],
) -> None:
    store = _FakeAskHistoryStore(
        [
            _record("11111111-1111-1111-1111-111111111111", "user-1"),
            _record("22222222-2222-2222-2222-222222222222", "other"),
        ]
    )
    client = _build_client(store)

    res = client.get(
        f"/ask/history?video_id={VIDEO_ID}", headers=_auth(token_factory(sub="user-1"))
    )

    assert res.status_code == 200
    body = res.json()
    assert body == [
        {
            "ask_id": "11111111-1111-1111-1111-111111111111",
            "query": "질문",
            "answer": "답변",
            "citations": _CITATIONS,
            "route": "factual",
            "latency_ms": 42,
            "error_code": None,
            "created_at": "2026-06-18T11:00:00Z",
        }
    ]
    assert store.calls == [("user-1", VIDEO_ID, 20)]  # 기본 limit 20


def test_list_ask_history_forwards_limit(token_factory: Callable[..., str]) -> None:
    store = _FakeAskHistoryStore([])
    client = _build_client(store)

    client.get(f"/ask/history?video_id={VIDEO_ID}&limit=5", headers=_auth(token_factory()))

    assert store.calls == [("user-1", VIDEO_ID, 5)]


def test_list_ask_history_requires_video_id(token_factory: Callable[..., str]) -> None:
    client = _build_client(_FakeAskHistoryStore([]))

    res = client.get("/ask/history", headers=_auth(token_factory()))

    assert res.status_code == 422


def test_list_ask_history_rejects_limit_over_100(token_factory: Callable[..., str]) -> None:
    client = _build_client(_FakeAskHistoryStore([]))

    res = client.get(f"/ask/history?video_id={VIDEO_ID}&limit=101", headers=_auth(token_factory()))

    assert res.status_code == 422


def test_list_ask_history_returns_empty_when_none(token_factory: Callable[..., str]) -> None:
    client = _build_client(_FakeAskHistoryStore([]))

    res = client.get(f"/ask/history?video_id={VIDEO_ID}", headers=_auth(token_factory()))

    assert res.status_code == 200
    assert res.json() == []

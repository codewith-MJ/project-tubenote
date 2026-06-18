"""GET /ask/history 라우터 — 경량 TestClient + fake store.

목록 조회가 본인·해당 영상 기록만 답변 전문·근거 포함으로 반환하고, video_id 필수·limit
범위(1~100)를 FastAPI 검증에 위임하는 계약만 본다(영속화는 fake, 실 DB 미사용).
"""

from collections.abc import Callable
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from api.dependencies import get_ask_history_store
from api.main import create_app
from ports.ask_history_store import AskHistoryCursor, AskHistoryPage, AskHistoryRecord

VIDEO_ID = "dQw4w9WgXcQ"
_CREATED_AT = datetime(2026, 6, 18, 11, 0, tzinfo=UTC)
_CITATIONS = [{"chunk_id": "c1", "quote": "인용", "anchor_sec": 18}]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class _FakeAskHistoryStore:
    """list_by_video 만 사용하는 더블 — keyset(커서)·limit+1 동작을 인메모리로 모사."""

    def __init__(self, records: list[AskHistoryRecord]) -> None:
        self._records = records
        self.calls: list[tuple[str, str, int, AskHistoryCursor | None]] = []

    def save(self, record: AskHistoryRecord) -> None:  # pragma: no cover - 본 라우터 미사용
        raise NotImplementedError

    def list_by_video(
        self,
        user_id: str,
        video_id: str,
        limit: int,
        before: AskHistoryCursor | None = None,
    ) -> AskHistoryPage:
        self.calls.append((user_id, video_id, limit, before))
        matched = [r for r in self._records if r.user_id == user_id and r.video_id == video_id]
        matched.sort(
            key=lambda r: (r.created_at, r.ask_id), reverse=True
        )  # (created_at, ask_id) DESC
        if before is not None:
            matched = [
                r for r in matched if (r.created_at, r.ask_id) < (before.created_at, before.ask_id)
            ]
        page = matched[:limit]
        has_more = len(matched) > limit  # 자르기 전 잔여로 다음 묶음 존재 판정
        next_cursor = (
            AskHistoryCursor(created_at=page[-1].created_at, ask_id=page[-1].ask_id)
            if has_more
            else None
        )
        return AskHistoryPage(records=page, next_cursor=next_cursor)


def _build_client(store: _FakeAskHistoryStore) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_ask_history_store] = lambda: store
    return TestClient(app)


def _record(ask_id: str, user_id: str, created_at: datetime = _CREATED_AT) -> AskHistoryRecord:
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
        created_at=created_at,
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
    assert body == {
        "items": [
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
        ],
        "next_cursor": None,  # 1건뿐이라 더 없음
    }
    assert store.calls == [("user-1", VIDEO_ID, 20, None)]  # 기본 limit 20, 커서 없음


def test_list_ask_history_forwards_limit(token_factory: Callable[..., str]) -> None:
    store = _FakeAskHistoryStore([])
    client = _build_client(store)

    client.get(f"/ask/history?video_id={VIDEO_ID}&limit=5", headers=_auth(token_factory()))

    assert store.calls == [("user-1", VIDEO_ID, 5, None)]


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
    assert res.json() == {"items": [], "next_cursor": None}


def test_list_ask_history_cursor_roundtrip_traverses_all_without_gaps(
    token_factory: Callable[..., str],
) -> None:
    """next_cursor 를 그대로 되돌려 페이지를 잇으면 전체를 끊김·중복 없이 최신순으로 순회한다."""
    records = [
        _record(
            f"{i:08d}-0000-0000-0000-000000000000",
            "user-1",
            datetime(2026, 6, 18, 10, i, tzinfo=UTC),
        )
        for i in range(5)
    ]
    client = _build_client(_FakeAskHistoryStore(records))
    token = token_factory(sub="user-1")

    seen: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        url = f"/ask/history?video_id={VIDEO_ID}&limit=2"
        if cursor is not None:
            url += f"&cursor={cursor}"
        body = client.get(url, headers=_auth(token)).json()
        seen.extend(item["ask_id"] for item in body["items"])
        pages += 1
        cursor = body["next_cursor"]
        if cursor is None:
            break

    expected = [r.ask_id for r in sorted(records, key=lambda r: r.created_at, reverse=True)]
    assert seen == expected  # 최신순, 누락·중복 없음
    assert len(set(seen)) == len(seen)
    assert pages == 3  # 2 + 2 + 1


def test_list_ask_history_rejects_malformed_cursor(token_factory: Callable[..., str]) -> None:
    client = _build_client(_FakeAskHistoryStore([]))

    res = client.get(
        f"/ask/history?video_id={VIDEO_ID}&cursor=!!!not-a-cursor",
        headers=_auth(token_factory()),
    )

    assert res.status_code == 422

"""POST /retrieve E2E — HTTP 매핑·인증·미인덱싱 404 검증.

융합 로직(RRF·필드 채움)은 application test_retrieve_service 에서 검증됨. 이 파일은
라우터 책임(요청 파싱, 미인덱싱 404, 결과 직렬화, 서비스 인자 전달)만 본다.
fake retrieve service + FakeVideoStore 를 dependency_overrides 로 주입한다.
"""

from collections.abc import Callable
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from api.dependencies import get_retrieve_service, get_video_store
from api.main import create_app
from application.retrieve_service import RetrievedChunk
from domain.models import Segment
from ports.video_store import Video

VIDEO_ID = "dQw4w9WgXcQ"
INDEXED_AT = datetime(2026, 5, 28, 10, 5, tzinfo=UTC)


class FakeVideoStore:
    """VideoStore 테스트 더블 — get 만 사용."""

    def __init__(self, videos: dict[str, Video]) -> None:
        self._videos = videos
        self.calls: list[str] = []

    def get(self, video_id: str) -> Video | None:
        self.calls.append(video_id)
        return self._videos.get(video_id)

    def create(  # pragma: no cover - 미사용
        self, video_id: str, title: str, duration_sec: int
    ) -> None:
        raise NotImplementedError

    def mark_indexed(self, video_id: str) -> None:  # pragma: no cover - 미사용
        raise NotImplementedError


def _indexed_video(video_id: str = VIDEO_ID) -> Video:
    return Video(video_id=video_id, title="제목", duration_sec=600, indexed_at=INDEXED_AT)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _build_client(
    *, video_store: FakeVideoStore, results: list[RetrievedChunk] | None = None
) -> tuple[TestClient, dict[str, tuple[str, str, int, str]]]:
    captured: dict[str, tuple[str, str, int, str]] = {}

    def fake_service(video_id: str, query: str, *, top_k: int, source: str) -> list[RetrievedChunk]:
        captured["args"] = (video_id, query, top_k, source)
        return results or []

    app = create_app()
    app.dependency_overrides[get_video_store] = lambda: video_store
    app.dependency_overrides[get_retrieve_service] = lambda: fake_service
    return TestClient(app), captured


def test_retrieve_returns_fused_results_shape(token_factory: Callable[..., str]) -> None:
    """dense+sparse 융합 결과를 8필드로 직렬화. sparse-only chunk 는 payload·dense_score null."""
    results = [
        RetrievedChunk(
            chunk_id="c1",
            score=0.5,
            dense_score=0.25,
            sparse_score=2.5,
            text="안녕하세요",
            start_sec=0,
            end_sec=60,
            chapter_index=0,
            segments=(Segment(start_sec=0, end_sec=60, text="안녕하세요"),),
        ),
        RetrievedChunk(
            chunk_id="c2",
            score=0.25,
            dense_score=None,
            sparse_score=1.5,
            text=None,
            start_sec=None,
            end_sec=None,
            chapter_index=None,
            segments=None,
        ),
    ]
    store = FakeVideoStore({VIDEO_ID: _indexed_video()})
    client, captured = _build_client(video_store=store, results=results)

    res = client.post(
        "/retrieve",
        json={"video_id": VIDEO_ID, "query": "인사"},
        headers=_auth(token_factory()),
    )

    assert res.status_code == 200
    assert res.json() == [
        {
            "chunk_id": "c1",
            "score": 0.5,
            "dense_score": 0.25,
            "sparse_score": 2.5,
            "text": "안녕하세요",
            "start_sec": 0,
            "end_sec": 60,
            "chapter_index": 0,
        },
        {
            "chunk_id": "c2",
            "score": 0.25,
            "dense_score": None,
            "sparse_score": 1.5,
            "text": None,
            "start_sec": None,
            "end_sec": None,
            "chapter_index": None,
        },
    ]
    # 기본 top_k(50)·source(caption)가 서비스로 전달됨
    assert captured["args"] == (VIDEO_ID, "인사", 50, "caption")


def test_retrieve_passes_custom_top_k_and_source(token_factory: Callable[..., str]) -> None:
    store = FakeVideoStore({VIDEO_ID: _indexed_video()})
    client, captured = _build_client(video_store=store)

    res = client.post(
        "/retrieve",
        json={"video_id": VIDEO_ID, "query": "q", "top_k": 5, "source": "caption"},
        headers=_auth(token_factory()),
    )

    assert res.status_code == 200
    assert captured["args"] == (VIDEO_ID, "q", 5, "caption")


def test_retrieve_unindexed_video_returns_404(token_factory: Callable[..., str]) -> None:
    """indexed_at 이 null 인 영상은 검색 대상이 아님 → 404(빈 결과 위장 금지)."""
    store = FakeVideoStore(
        {VIDEO_ID: Video(video_id=VIDEO_ID, title="대기", duration_sec=600, indexed_at=None)}
    )
    client, captured = _build_client(video_store=store)

    res = client.post(
        "/retrieve", json={"video_id": VIDEO_ID, "query": "q"}, headers=_auth(token_factory())
    )

    assert res.status_code == 404
    assert res.json()["detail"]["error_code"] == "video_not_indexed"
    assert "args" not in captured  # 서비스 미호출


def test_retrieve_missing_video_returns_404(token_factory: Callable[..., str]) -> None:
    store = FakeVideoStore({})
    client, captured = _build_client(video_store=store)

    res = client.post(
        "/retrieve", json={"video_id": VIDEO_ID, "query": "q"}, headers=_auth(token_factory())
    )

    assert res.status_code == 404
    assert res.json()["detail"]["error_code"] == "video_not_indexed"
    assert "args" not in captured


def test_retrieve_requires_auth() -> None:
    store = FakeVideoStore({VIDEO_ID: _indexed_video()})
    client, _ = _build_client(video_store=store)

    res = client.post("/retrieve", json={"video_id": VIDEO_ID, "query": "q"})

    assert res.status_code == 401
    assert res.json()["detail"]["error_code"] == "auth_required"
    assert store.calls == []  # 인증 실패 시 video 조회·서비스 미호출

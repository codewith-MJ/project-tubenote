"""QdrantVectorStore 계약 테스트 (실제 Qdrant, conftest 의 고유 collection 으로 격리).

검증 대상:
- upsert → search happy path (payload·segments 복원 포함)
- video_id + source 필터가 다른 영상·다른 source 를 제외하는지
- 동일 chunk_id 재upsert 시 point 수 불변(결정적 point id 매핑에 의한 멱등)
- list_chunk_texts 가 video_id + source 의 모든 (chunk_id, text) 를 반환하는지 (BM25 lazy rebuild)
"""

import pytest
from qdrant_client import QdrantClient

from adapters.qdrant.vector_store import QdrantVectorStore
from domain.models import Segment
from ports.vector_store import VectorPoint, VectorStoreError

_DIM = 1024


def _vector(value: float) -> list[float]:
    """1024 차원 테스트 벡터. 첫 성분만 value, 나머지 0 → cosine 방향 구분 가능(영벡터 회피)."""
    vec = [0.0] * _DIM
    vec[0] = value
    return vec


def _point(
    *,
    chunk_id: str,
    video_id: str,
    source: str,
    value: float,
    segments: tuple[Segment, ...] | None = (),
) -> VectorPoint:
    return VectorPoint(
        chunk_id=chunk_id,
        vector=_vector(value),
        video_id=video_id,
        chapter_index=0,
        start_sec=0,
        end_sec=60,
        text=f"text-{chunk_id}",
        source=source,
        segments=segments,
    )


def test_upsert_then_search_returns_hit_with_segments(store: QdrantVectorStore) -> None:
    segments = (
        Segment(start_sec=0, end_sec=3, text="안녕"),
        Segment(start_sec=3, end_sec=7, text="하세요"),
    )
    point = _point(
        chunk_id="vidA:caption:0:0",
        video_id="vidA",
        source="caption",
        value=1.0,
        segments=segments,
    )
    store.upsert([point])

    hits = store.search(_vector(1.0), video_id="vidA", source="caption", top_k=5)

    assert len(hits) == 1
    hit = hits[0]
    assert hit.chunk_id == "vidA:caption:0:0"
    assert hit.video_id == "vidA"
    assert hit.source == "caption"
    assert hit.text == "text-vidA:caption:0:0"
    assert hit.segments == segments


def test_upsert_then_search_returns_hit_without_segments(
    store: QdrantVectorStore, qdrant_client: QdrantClient
) -> None:
    """summary 등 segments 없는 chunk — None 으로 적재되고 None 으로 복원된다.

    payload 엔 segments 키 자체가 없어야 한다(null 저장 아님 — 이슈 #8 명세).
    """
    point = _point(
        chunk_id="vidA:summary:0",
        video_id="vidA",
        source="summary",
        value=1.0,
        segments=None,
    )
    store.upsert([point])

    hits = store.search(_vector(1.0), video_id="vidA", source="summary", top_k=5)

    assert len(hits) == 1
    assert hits[0].segments is None

    stored = qdrant_client.scroll(store.collection, with_payload=True, limit=1)[0]
    assert "segments" not in (stored[0].payload or {})


def test_search_filters_out_other_video_and_source(store: QdrantVectorStore) -> None:
    store.upsert(
        [
            _point(chunk_id="vidA:caption:0:0", video_id="vidA", source="caption", value=1.0),
            _point(chunk_id="vidB:caption:0:0", video_id="vidB", source="caption", value=1.0),
            _point(chunk_id="vidA:summary:0:0", video_id="vidA", source="summary", value=1.0),
        ]
    )

    hits = store.search(_vector(1.0), video_id="vidA", source="caption", top_k=10)

    assert [h.chunk_id for h in hits] == ["vidA:caption:0:0"]


def test_reupsert_same_chunk_id_is_idempotent(
    store: QdrantVectorStore, qdrant_client: QdrantClient
) -> None:
    point = _point(chunk_id="vidA:caption:0:0", video_id="vidA", source="caption", value=1.0)
    store.upsert([point])
    store.upsert([point])

    count = qdrant_client.count(store.collection).count
    assert count == 1


def test_list_chunk_texts_returns_all_caption_chunks(store: QdrantVectorStore) -> None:
    """BM25 lazy rebuild 용 — search(top_k 유사도)와 달리 영상의 caption chunk 전부를 돌려준다."""
    store.upsert(
        [
            _point(chunk_id="vidA:caption:0:0", video_id="vidA", source="caption", value=1.0),
            _point(chunk_id="vidA:caption:0:1", video_id="vidA", source="caption", value=0.5),
            _point(chunk_id="vidA:caption:1:0", video_id="vidA", source="caption", value=0.2),
        ]
    )

    chunks = store.list_chunk_texts("vidA", source="caption")

    assert set(chunks) == {
        ("vidA:caption:0:0", "text-vidA:caption:0:0"),
        ("vidA:caption:0:1", "text-vidA:caption:0:1"),
        ("vidA:caption:1:0", "text-vidA:caption:1:0"),
    }


def test_list_chunk_texts_filters_by_video_and_source(store: QdrantVectorStore) -> None:
    store.upsert(
        [
            _point(chunk_id="vidA:caption:0:0", video_id="vidA", source="caption", value=1.0),
            _point(chunk_id="vidB:caption:0:0", video_id="vidB", source="caption", value=1.0),
            _point(chunk_id="vidA:summary:0:0", video_id="vidA", source="summary", value=1.0),
        ]
    )

    chunks = store.list_chunk_texts("vidA", source="caption")

    assert chunks == [("vidA:caption:0:0", "text-vidA:caption:0:0")]


def test_list_chunk_texts_unknown_video_returns_empty(store: QdrantVectorStore) -> None:
    assert store.list_chunk_texts("missing", source="caption") == []


def test_ensure_collection_creates_payload_indexes(
    store: QdrantVectorStore, qdrant_client: QdrantClient
) -> None:
    schema = qdrant_client.get_collection(store.collection).payload_schema

    assert "video_id" in schema
    assert "source" in schema


def test_upsert_rejects_wrong_dimension() -> None:
    """차원 불일치는 네트워크 호출 전 명시적 throw — 실 Qdrant 불필요(서버 미가용에도 실행)."""
    store = QdrantVectorStore(client=object(), collection="unused", dim=_DIM)  # type: ignore[arg-type]
    bad_point = VectorPoint(
        chunk_id="vidA:caption:0:0",
        vector=[1.0, 2.0, 3.0],
        video_id="vidA",
        chapter_index=0,
        start_sec=0,
        end_sec=60,
        text="text",
        source="caption",
        segments=(),
    )

    with pytest.raises(VectorStoreError):
        store.upsert([bad_point])


def _record_client_kwargs(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """QdrantClient 생성자 인자를 가로채 기록 — 실 연결 없이 from_url 배선만 검증."""
    captured: dict[str, object] = {}

    def fake_client(**kwargs: object) -> object:
        captured.update(kwargs)
        return object()

    monkeypatch.setattr("adapters.qdrant.vector_store.QdrantClient", fake_client)
    return captured


def test_from_url_passes_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """클라우드(인증) 연결용 — from_url 이 api_key 를 QdrantClient 로 전달하는지."""
    captured = _record_client_kwargs(monkeypatch)

    QdrantVectorStore.from_url("https://cloud.example:6333", api_key="secret")

    assert captured == {"url": "https://cloud.example:6333", "api_key": "secret"}


def test_from_url_without_api_key_passes_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """로컬(키 없음) 불변 — api_key 미지정 시 None 으로 전달돼 docker 로컬 동작이 깨지지 않음."""
    captured = _record_client_kwargs(monkeypatch)

    QdrantVectorStore.from_url("http://localhost:6333")

    assert captured == {"url": "http://localhost:6333", "api_key": None}

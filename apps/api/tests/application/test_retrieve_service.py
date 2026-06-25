"""HybridRetrieve 서비스 테스트 — 모든 포트는 fake.

검증 대상:
- query 를 Embedder 로 임베딩해 그 벡터로 VectorStore.search 를 호출
- dense(VectorStore)·sparse(SparseIndex) 후보를 domain RRF 로 융합한 score·정렬
- 결과 각 항목의 payload(text·start_sec·end_sec·chapter_index)가 dense SearchHit 에서 채워짐
- dense_score/sparse_score = 각 인덱스 원점수, 미등장 인덱스는 None
- dense 에만/sparse 에만 등장한 chunk 처리 (sparse-only 는 payload None)
- top_k 기본값(factual=50)이 두 검색과 RRF 절단에 전달
"""

import pytest

from application.retrieve_service import (
    FACTUAL_RETRIEVE_TOP_K,
    OVERVIEW_RETRIEVE_TOP_K,
    hybrid_retrieve,
    retrieve_for_route,
)
from domain.models import Segment
from ports.vector_store import SearchHit

VIDEO_ID = "dQw4w9WgXcQ"
QUERY = "오디오 멘탈헬스 영향"
QUERY_VECTOR = [0.11, 0.22, 0.33]


def _hit(
    chunk_id: str,
    score: float,
    *,
    chapter_index: int,
    start: int,
    end: int,
    text: str,
    source: str = "caption",
    segments: tuple[Segment, ...] | None = None,
) -> SearchHit:
    # summary hit 은 자막 줄(segments)이 없다 — 기본은 caption 처럼 text 한 줄로 채움.
    if segments is None and source == "caption":
        segments = (Segment(start_sec=start, end_sec=end, text=text),)
    return SearchHit(
        chunk_id=chunk_id,
        video_id=VIDEO_ID,
        chapter_index=chapter_index,
        start_sec=start,
        end_sec=end,
        text=text,
        source=source,
        segments=segments,
        score=score,
    )


class _FakeEmbedder:
    """texts 마다 고정 벡터 1개 반환. 받은 texts 를 기록."""

    def __init__(self, vector: list[float]) -> None:
        self._vector = vector
        self.embed_calls: list[list[str]] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.embed_calls.append(texts)
        return [self._vector for _ in texts]


class _FakeVectorStore:
    """search 는 preset hits 를 반환하고 호출 인자를 기록. ensure_collection/upsert 는 미사용."""

    def __init__(self, hits: list[SearchHit]) -> None:
        self._hits = hits
        self.search_calls: list[dict] = []

    def ensure_collection(self) -> None:  # pragma: no cover - 미사용
        raise AssertionError("retrieve 경로에서 호출되지 않아야 함")

    def upsert(self, points) -> None:  # pragma: no cover - 미사용
        raise AssertionError("retrieve 경로에서 호출되지 않아야 함")

    def search(self, query_vector, *, video_id, source, top_k):
        self.search_calls.append(
            {"query_vector": query_vector, "video_id": video_id, "source": source, "top_k": top_k}
        )
        return self._hits


class _FakeSparseIndex:
    """search 는 preset (chunk_id, score) 목록을 반환하고 호출 인자를 기록."""

    def __init__(self, results: list[tuple[str, float]]) -> None:
        self._results = results
        self.search_calls: list[dict] = []

    def build(self, video_id, docs) -> None:  # pragma: no cover - 미사용
        raise AssertionError("retrieve 경로에서 호출되지 않아야 함")

    def search(self, video_id, query, top_k):
        self.search_calls.append({"video_id": video_id, "query": query, "top_k": top_k})
        return self._results


def _run(*, hits, sparse, embedder=None, top_k=None):
    embedder = embedder or _FakeEmbedder(QUERY_VECTOR)
    vector_store = _FakeVectorStore(hits)
    sparse_index = _FakeSparseIndex(sparse)
    kwargs = {} if top_k is None else {"top_k": top_k}
    results = hybrid_retrieve(
        VIDEO_ID,
        QUERY,
        embedder=embedder,
        vector_store=vector_store,
        sparse_index=sparse_index,
        **kwargs,
    )
    return results, embedder, vector_store, sparse_index


# dense·sparse 가 부분적으로 겹치는 표준 fixture.
#   dense 순위: c1(0), c2(1), c3(2)   sparse 순위: c3(0), c1(1), c4(2)
_DENSE_HITS = [
    _hit("c1", 0.9, chapter_index=0, start=0, end=10, text="첫 청크"),
    _hit("c2", 0.8, chapter_index=0, start=10, end=20, text="둘째 청크"),
    _hit("c3", 0.7, chapter_index=1, start=20, end=30, text="셋째 청크"),
]
_SPARSE_RESULTS = [("c3", 5.0), ("c1", 3.0), ("c4", 1.0)]


def test_query_embedded_and_vector_searched_with_that_vector():
    _, embedder, vector_store, sparse_index = _run(hits=_DENSE_HITS, sparse=_SPARSE_RESULTS)

    assert embedder.embed_calls == [[QUERY]]  # query 1건만 임베딩
    call = vector_store.search_calls[0]
    assert call["query_vector"] == QUERY_VECTOR  # 임베딩 결과 벡터로 검색
    assert call["video_id"] == VIDEO_ID
    assert call["source"] == "caption"
    assert sparse_index.search_calls[0]["query"] == QUERY  # sparse 는 원문 query


def test_rrf_score_and_ordering():
    results, *_ = _run(hits=_DENSE_HITS, sparse=_SPARSE_RESULTS)

    # RRF(k=60), rank 0-based:
    #   c1 = 1/60(dense0) + 1/61(sparse1)
    #   c3 = 1/62(dense2) + 1/60(sparse0)
    #   c2 = 1/61(dense1)
    #   c4 = 1/62(sparse2)
    # 정렬: score 내림차순 → c1 > c3 > c2 > c4
    assert [r.chunk_id for r in results] == ["c1", "c3", "c2", "c4"]
    by_id = {r.chunk_id: r for r in results}
    assert by_id["c1"].score == pytest.approx(1 / 60 + 1 / 61)
    assert by_id["c3"].score == pytest.approx(1 / 62 + 1 / 60)
    assert by_id["c2"].score == pytest.approx(1 / 61)
    assert by_id["c4"].score == pytest.approx(1 / 62)


def test_raw_scores_present_per_index_else_none():
    results, *_ = _run(hits=_DENSE_HITS, sparse=_SPARSE_RESULTS)
    by_id = {r.chunk_id: r for r in results}

    # 양쪽 등장
    assert by_id["c1"].dense_score == pytest.approx(0.9)
    assert by_id["c1"].sparse_score == pytest.approx(3.0)
    # dense 에만
    assert by_id["c2"].dense_score == pytest.approx(0.8)
    assert by_id["c2"].sparse_score is None
    # sparse 에만
    assert by_id["c4"].dense_score is None
    assert by_id["c4"].sparse_score == pytest.approx(1.0)


def test_payload_filled_from_dense_searchhit():
    results, *_ = _run(hits=_DENSE_HITS, sparse=_SPARSE_RESULTS)
    by_id = {r.chunk_id: r for r in results}

    c3 = by_id["c3"]
    assert c3.text == "셋째 청크"
    assert c3.start_sec == 20
    assert c3.end_sec == 30
    assert c3.chapter_index == 1


def test_sparse_only_chunk_has_none_payload():
    results, *_ = _run(hits=_DENSE_HITS, sparse=_SPARSE_RESULTS)
    by_id = {r.chunk_id: r for r in results}

    c4 = by_id["c4"]  # dense 미등장 → payload 출처 없음
    assert c4.text is None
    assert c4.start_sec is None
    assert c4.end_sec is None
    assert c4.chapter_index is None


def test_segments_filled_from_dense_searchhit():
    results, *_ = _run(hits=_DENSE_HITS, sparse=_SPARSE_RESULTS)
    by_id = {r.chunk_id: r for r in results}

    # dense SearchHit 의 segments(자막 줄)가 그대로 부착됨 — Anchor 정밀도 원천
    c3 = by_id["c3"]
    assert c3.segments == (Segment(start_sec=20, end_sec=30, text="셋째 청크"),)


def test_sparse_only_chunk_has_none_segments():
    results, *_ = _run(hits=_DENSE_HITS, sparse=_SPARSE_RESULTS)
    by_id = {r.chunk_id: r for r in results}

    c4 = by_id["c4"]  # dense 미등장 → segments 출처 없음
    assert c4.segments is None


def test_default_top_k_is_factual_50_and_passed_through():
    _, _, vector_store, sparse_index = _run(hits=_DENSE_HITS, sparse=_SPARSE_RESULTS)

    assert FACTUAL_RETRIEVE_TOP_K == 50
    assert vector_store.search_calls[0]["top_k"] == 50
    assert sparse_index.search_calls[0]["top_k"] == 50


def test_top_k_truncates_results():
    results, *_ = _run(hits=_DENSE_HITS, sparse=_SPARSE_RESULTS, top_k=2)

    # 융합 후보 4개 중 상위 2개만
    assert [r.chunk_id for r in results] == ["c1", "c3"]


# --- retrieve_for_route (Route별 Specialist 검색 설정 분기) ---

# summary chunk 는 Chapter 당 1개꼴, 자막 줄(segments) 없음(source="summary").
_SUMMARY_HITS = [
    _hit("s0", 0.9, chapter_index=0, start=0, end=30, text="0번 챕터 요약", source="summary"),
    _hit("s1", 0.8, chapter_index=1, start=30, end=60, text="1번 챕터 요약", source="summary"),
]


def _run_route(route, *, hits, sparse):
    embedder = _FakeEmbedder(QUERY_VECTOR)
    vector_store = _FakeVectorStore(hits)
    sparse_index = _FakeSparseIndex(sparse)
    results = retrieve_for_route(
        route,
        VIDEO_ID,
        QUERY,
        embedder=embedder,
        vector_store=vector_store,
        sparse_index=sparse_index,
    )
    return results, embedder, vector_store, sparse_index


def test_overview_searches_summary_source_dense_only():
    _, _, vector_store, sparse_index = _run_route(
        "overview", hits=_SUMMARY_HITS, sparse=_SPARSE_RESULTS
    )

    assert OVERVIEW_RETRIEVE_TOP_K == 20
    call = vector_store.search_calls[0]
    assert call["source"] == "summary"  # 요약 chunk 만 검색
    assert call["top_k"] == 20
    assert sparse_index.search_calls == []  # sparse 미호출 — caption 누수 차단


def test_overview_results_ranked_by_dense_only():
    results, *_ = _run_route("overview", hits=_SUMMARY_HITS, sparse=_SPARSE_RESULTS)

    # 빈 sparse 라 dense 순위 그대로, sparse_score 는 전부 None
    assert [r.chunk_id for r in results] == ["s0", "s1"]
    assert all(r.sparse_score is None for r in results)
    assert results[0].dense_score == pytest.approx(0.9)


def test_factual_route_delegates_to_hybrid():
    _, _, vector_store, sparse_index = _run_route(
        "factual", hits=_DENSE_HITS, sparse=_SPARSE_RESULTS
    )

    call = vector_store.search_calls[0]
    assert call["source"] == "caption"  # 자막 조각 검색
    assert call["top_k"] == 50
    assert sparse_index.search_calls[0]["top_k"] == 50  # dense+sparse 융합 유지

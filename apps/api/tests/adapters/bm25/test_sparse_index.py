"""Bm25SparseIndex 테스트 — 포트 계약(외부 인프라 불필요, fake provider).

검증: build→search 관련 chunk 상위 / lazy rebuild 시 provider 호출·재구성 /
영상 간 인덱스 독립성 / provider 예외 전파(사일런트 금지).
"""

import pytest

from adapters.bm25.sparse_index import Bm25SparseIndex

# (chunk_id, text) 샘플 — 화이트스페이스 토큰화 기준 키워드가 갈리도록 구성.
_DOCS_A = [
    ("a1", "파이썬 비동기 프로그래밍 async await"),
    ("a2", "데이터베이스 인덱스 튜닝과 쿼리 최적화"),
    ("a3", "도커 컨테이너 배포 파이프라인"),
]
# 문서 3개 이상 — BM25 IDF 는 한 단어가 문서 절반 이상에 나오면 0(변별력 없음)이 된다.
# corpus 가 너무 작으면(예: 2개) 1개에만 나와도 절반이라 IDF=0 이 되어 실제 매칭도 0점이 됨.
_DOCS_B = [
    ("b1", "리액트 훅스 useEffect 렌더링"),
    ("b2", "타입스크립트 제네릭 타입 추론"),
    ("b3", "노드 백엔드 익스프레스 라우팅"),
]


def _provider_raising(*args: object, **kwargs: object) -> list[tuple[str, str]]:
    raise RuntimeError("provider 가 호출되면 안 됨")


def test_build_then_search_ranks_relevant_chunk_first() -> None:
    index = Bm25SparseIndex(chunk_text_provider=_provider_raising)
    index.build("vidA", _DOCS_A)

    hits = index.search("vidA", "쿼리 최적화", top_k=3)

    assert hits, "매칭 결과가 있어야 함"
    assert hits[0][0] == "a2"  # 최적화·쿼리 키워드를 가진 청크가 1위
    # score 내림차순
    scores = [score for _, score in hits]
    assert scores == sorted(scores, reverse=True)


def test_search_filters_non_matching_zero_score() -> None:
    index = Bm25SparseIndex(chunk_text_provider=_provider_raising)
    index.build("vidA", _DOCS_A)

    # 어느 문서와도 안 겹치는 쿼리 → 매칭 0건
    hits = index.search("vidA", "전혀없는키워드", top_k=3)

    assert hits == []


def test_lazy_rebuild_invokes_provider_when_missing() -> None:
    calls: list[str] = []

    def provider(video_id: str) -> list[tuple[str, str]]:
        calls.append(video_id)
        return _DOCS_A

    index = Bm25SparseIndex(chunk_text_provider=provider)
    # build 없이 곧장 search → 인덱스 없음 → provider 로 재구성
    hits = index.search("vidA", "도커 배포", top_k=2)

    assert calls == ["vidA"]  # provider 가 정확히 1회, 해당 video_id 로 호출
    assert hits[0][0] == "a3"

    # 한번 재구성되면 두 번째 검색은 provider 재호출 없음
    index.search("vidA", "async", top_k=2)
    assert calls == ["vidA"]


def test_videos_are_isolated() -> None:
    index = Bm25SparseIndex(chunk_text_provider=_provider_raising)
    index.build("vidA", _DOCS_A)
    index.build("vidB", _DOCS_B)

    # B 의 쿼리는 A 의 청크를 절대 반환하지 않음
    hits = index.search("vidB", "리액트 훅스", top_k=3)

    assert all(chunk_id.startswith("b") for chunk_id, _ in hits)
    assert hits[0][0] == "b1"


def test_lazy_rebuild_propagates_provider_error() -> None:
    class _ProviderError(Exception):
        pass

    def provider(video_id: str) -> list[tuple[str, str]]:
        raise _ProviderError("Qdrant 다운")

    index = Bm25SparseIndex(chunk_text_provider=provider)
    # provider 실패를 빈 결과로 위장하지 않고 전파해야 함
    with pytest.raises(_ProviderError):
        index.search("missing", "아무거나", top_k=3)

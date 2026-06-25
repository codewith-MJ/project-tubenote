"""CohereReranker 테스트 — 포트 계약 + 실제 Cohere Rerank 계약(skip-if-unavailable).

단위(주입 가짜 rerank): 빈 입력 → RerankError 명시적 throw(사일런트 금지), .results 의
index/relevance_score 매핑·Cohere 정렬 순서 보존·model/query/documents/top_n 전달 검증,
API/네트워크 오류 → RerankError wrap, from_api_key 배선 검증.
계약(실제 Cohere): 관련 문서가 무관 문서보다 상위 순위.
"""

from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from cohere.core.api_error import ApiError

from adapters.cohere.reranker import CohereReranker
from ports.reranker import RerankError, RerankResult


def _reranker_returning(
    items: list[tuple[int, float]], *, record: dict[str, Any] | None = None
) -> CohereReranker:
    """Cohere v2 응답(.results[].index/.relevance_score)을 흉내내는 가짜 rerank 주입.

    items 는 Cohere 가 돌려주는 순서(이미 relevance 내림차순·top_n 절단됨) 그대로.
    """

    def fake_rerank(**kwargs: Any) -> Any:
        if record is not None:
            record.update(kwargs)
        results = [SimpleNamespace(index=index, relevance_score=score) for index, score in items]
        return SimpleNamespace(results=results)

    return CohereReranker(rerank=fake_rerank, model="rerank-v3.5")


def test_rerank_empty_documents_raises() -> None:
    reranker = _reranker_returning([])
    with pytest.raises(RerankError):
        reranker.rerank("질문", [], top_k=5)


def test_rerank_maps_results_preserving_cohere_order() -> None:
    # Cohere 가 documents[1] 을 최고점으로 내림차순 정렬해 돌려줌 → 그 순서 그대로 매핑.
    reranker = _reranker_returning([(1, 0.9), (2, 0.5), (0, 0.1)])

    results = reranker.rerank("질문", ["a", "b", "c"], top_k=3)

    assert [r.index for r in results] == [1, 2, 0]
    assert [r.score for r in results] == [0.9, 0.5, 0.1]
    assert all(isinstance(r, RerankResult) for r in results)
    assert type(results[0].score) is float


def test_rerank_passes_model_query_documents_and_top_n() -> None:
    record: dict[str, Any] = {}
    reranker = _reranker_returning([(0, 0.3)], record=record)

    reranker.rerank("고양이", ["문서A", "문서B"], top_k=5)

    assert record == {
        "model": "rerank-v3.5",
        "query": "고양이",
        "documents": ["문서A", "문서B"],
        "top_n": 5,
    }


def test_rerank_wraps_api_error() -> None:
    def fake_rerank(**kwargs: Any) -> Any:
        raise ApiError(status_code=401, body="unauthorized")

    reranker = CohereReranker(rerank=fake_rerank, model="rerank-v3.5")
    with pytest.raises(RerankError):
        reranker.rerank("질문", ["a"], top_k=5)


def test_rerank_wraps_transport_error() -> None:
    def fake_rerank(**kwargs: Any) -> Any:
        raise httpx.ConnectError("connection refused")

    reranker = CohereReranker(rerank=fake_rerank, model="rerank-v3.5")
    with pytest.raises(RerankError):
        reranker.rerank("질문", ["a"], top_k=5)


def test_from_api_key_passes_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """from_api_key 가 ClientV2 에 api_key 를 전달하고 rerank 바운드를 주입하는지(실 연결 없이)."""
    captured: dict[str, object] = {}

    def fake_client(**kwargs: object) -> object:
        captured.update(kwargs)
        # from_api_key 가 client.rerank 을 즉시 읽으므로 속성 노출 필요.
        return SimpleNamespace(rerank=lambda **kw: SimpleNamespace(results=[]))

    monkeypatch.setattr("adapters.cohere.reranker.ClientV2", fake_client)

    CohereReranker.from_api_key("secret", model="rerank-v3.5")

    assert captured == {"api_key": "secret"}


# --- 실제 Cohere Rerank 계약 (skip-if-unavailable) ---


def test_real_cohere_ranks_relevant_above_irrelevant(cohere_reranker: CohereReranker) -> None:
    documents = ["파이썬은 프로그래밍 언어다", "고양이는 사료를 하루 두 번 준다"]
    results = cohere_reranker.rerank("고양이 키우는 법", documents, top_k=2)

    assert results[0].index == 1  # 고양이 문서가 1순위
    assert results[0].score > results[1].score

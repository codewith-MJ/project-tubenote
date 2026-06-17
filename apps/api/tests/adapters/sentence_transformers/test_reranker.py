"""SentenceTransformersReranker 테스트 — 포트 계약 + 실모델 계약(opt-in).

단위(주입 가짜 predict): 빈 입력·점수 개수 불일치·추론 실패 → RerankError 명시적 throw
(사일런트 금지), score 내림차순·top_k 절단·index 매핑·(query, doc) 쌍 전달 검증.
계약(실모델, RUN_RERANKER_CONTRACT 게이트): 관련 문서가 무관 문서보다 상위 순위.
"""

from typing import Any

import pytest

from adapters.sentence_transformers.reranker import SentenceTransformersReranker
from ports.reranker import RerankError, RerankResult


def _reranker_returning(
    scores: list[float], *, record: dict[str, Any] | None = None
) -> SentenceTransformersReranker:
    def fake_predict(pairs: list[tuple[str, str]]) -> list[float]:
        if record is not None:
            record["pairs"] = pairs
        return scores

    return SentenceTransformersReranker(predict=fake_predict)


def test_rerank_empty_documents_raises() -> None:
    reranker = _reranker_returning([])
    with pytest.raises(RerankError):
        reranker.rerank("질문", [], top_k=5)


def test_rerank_score_count_mismatch_raises() -> None:
    # 문서 2개인데 점수 1개
    reranker = _reranker_returning([0.9])
    with pytest.raises(RerankError):
        reranker.rerank("질문", ["a", "b"], top_k=5)


def test_rerank_wraps_runtime_error() -> None:
    def fake_predict(pairs: list[tuple[str, str]]) -> list[float]:
        raise RuntimeError("MPS 연산 미지원")

    reranker = SentenceTransformersReranker(predict=fake_predict)
    with pytest.raises(RerankError):
        reranker.rerank("질문", ["a"], top_k=5)


def test_rerank_sorts_descending_and_keeps_index() -> None:
    # documents[1] 이 최고점 → 첫 결과의 index 는 1
    reranker = _reranker_returning([0.1, 0.9, 0.5])

    results = reranker.rerank("질문", ["a", "b", "c"], top_k=3)

    assert [r.index for r in results] == [1, 2, 0]
    assert [r.score for r in results] == [0.9, 0.5, 0.1]
    assert all(isinstance(r, RerankResult) for r in results)


def test_rerank_truncates_to_top_k() -> None:
    reranker = _reranker_returning([0.1, 0.9, 0.5, 0.7])

    results = reranker.rerank("질문", ["a", "b", "c", "d"], top_k=2)

    assert len(results) == 2
    assert [r.index for r in results] == [1, 3]


def test_rerank_passes_query_document_pairs() -> None:
    record: dict[str, Any] = {}
    reranker = _reranker_returning([0.2, 0.1], record=record)

    reranker.rerank("고양이", ["문서A", "문서B"], top_k=2)

    assert record["pairs"] == [("고양이", "문서A"), ("고양이", "문서B")]


def test_rerank_handles_numpy_scores() -> None:
    # 실제 CrossEncoder.predict 는 numpy ndarray(np.float32)를 돌려준다. 모델 없이 그 타입만
    # 흘려, ndarray 를 정렬하고 score 가 순수 float 로 변환되는지 확인한다(실모델 계약 테스트는
    # 평소 게이트로 빠지므로 ndarray 경로를 가벼운 단위 테스트로 커버).
    import numpy as np

    def fake_predict(pairs: list[tuple[str, str]]) -> np.ndarray:
        return np.array([0.1, 0.9], dtype=np.float32)

    reranker = SentenceTransformersReranker(predict=fake_predict)

    results = reranker.rerank("질문", ["a", "b"], top_k=2)

    assert results[0].index == 1
    assert type(results[0].score) is float  # np.float32 가 아닌 순수 float


# --- 실모델 계약 (RUN_RERANKER_CONTRACT 게이트) ---


def test_real_reranker_ranks_relevant_above_irrelevant(
    real_reranker: SentenceTransformersReranker,
) -> None:
    documents = ["파이썬은 프로그래밍 언어다", "고양이는 사료를 하루 두 번 준다"]
    results = real_reranker.rerank("고양이 키우는 법", documents, top_k=2)

    assert results[0].index == 1  # 고양이 문서가 1순위
    assert results[0].score > results[1].score

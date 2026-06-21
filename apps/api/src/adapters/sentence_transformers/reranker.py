"""Reranker 포트의 인프로세스 구현 (기본 bge-reranker-v2-m3, ADR 0001).

sentence-transformers 의 CrossEncoder.predict 로 (query, document) 쌍마다 관련도 점수를 받아
score 내림차순 상위 top_k 를 반환한다. 테스트·버전 견고성을 위해 predict 바운드 메서드를
콜러블로 주입받는다(ollama/openai 어댑터의 주입 패턴과 동일). 운영 배선은 from_model_name 이
CrossEncoder 를 만들어 넘긴다.

무거운 의존(torch·sentence_transformers)은 from_model_name·_resolve_device 안에서만 import 한다 —
단위 테스트는 가짜 predict 만 주입하므로 모듈 로드 시 torch 를 끌어오지 않는다.

실패는 사일런트로 삼키지 않는다(루트 절대 규칙):
- 빈 documents / 점수 개수가 documents 와 다름 → RerankError
- 추론 호출 실패(torch RuntimeError 계열) → RerankError 로 wrap. 그래프 노드(U3)가 이 타입만
  잡아 retrieve 결과로 graceful degradation 하므로, 알 수 없는 예외는 raw 전파(시끄러운 실패).
"""

from collections.abc import Callable
from typing import Any

from langsmith import traceable

from ports.reranker import RerankError, RerankResult

_DEFAULT_MODEL = "BAAI/bge-reranker-v2-m3"
_DEFAULT_DEVICE = "auto"


def _resolve_device(device: str) -> str:
    """RERANKER_DEVICE 해석. auto → MPS 가능하면 mps, 아니면 cpu. 그 외 값은 그대로 사용."""
    if device != "auto":
        return device
    import torch

    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


class SentenceTransformersReranker:
    def __init__(self, *, predict: Callable[..., Any]) -> None:
        self._predict = predict

    @classmethod
    def from_model_name(
        cls, model: str = _DEFAULT_MODEL, *, device: str = _DEFAULT_DEVICE
    ) -> "SentenceTransformersReranker":
        from sentence_transformers import CrossEncoder

        encoder = CrossEncoder(model, device=_resolve_device(device))
        return cls(predict=encoder.predict)

    @traceable(run_type="tool", name="rerank")
    def rerank(self, query: str, documents: list[str], top_k: int) -> list[RerankResult]:
        if not documents:
            raise RerankError("재정렬 입력 documents 가 비어 있음")

        pairs = [(query, document) for document in documents]
        try:
            scores = self._predict(pairs)
        except RuntimeError as exc:
            raise RerankError(f"재정렬 추론 실패: {exc}") from exc

        scores = [float(score) for score in scores]
        if len(scores) != len(documents):
            raise RerankError(f"점수 개수 불일치: documents {len(documents)}, scores {len(scores)}")

        ranked = sorted(enumerate(scores), key=lambda pair: pair[1], reverse=True)
        return [RerankResult(index=index, score=score) for index, score in ranked[:top_k]]

"""Reranker 포트의 Cohere Rerank 호스팅 구현 (기본 rerank-v3.5, ADR 0014).

cohere.ClientV2.rerank 로 호스팅 추론을 호출한다(배포용 — torch·로컬 모델 불필요). 테스트·
버전 견고성을 위해 rerank 콜러블을 주입받는다(huggingface/sentence_transformers 어댑터의
주입 패턴과 동일). 운영 배선은 from_api_key 가 ClientV2 를 만들어 넘긴다.

Cohere v2 rerank 는 documents(list[str])를 직접 받고, .results 를 relevance_score 내림차순으로
이미 정렬해 top_n 으로 잘라 돌려준다 → 그대로 RerankResult 로 매핑한다(재정렬 불필요).

실패는 사일런트로 삼키지 않는다(루트 절대 규칙):
- 빈 documents → RerankError
- API 오류(ApiError)·네트워크/타임아웃(httpx) → RerankError 로 wrap. 그래프 노드가 이 타입만
  잡아 retrieve 결과로 graceful degradation 하므로, 알 수 없는 예외는 raw 전파(시끄러운 실패).
"""

from collections.abc import Callable
from typing import Any

import httpx
from cohere import ClientV2
from cohere.core.api_error import ApiError
from langsmith import traceable

from ports.reranker import RerankError, RerankResult

_DEFAULT_MODEL = "rerank-v3.5"


class CohereReranker:
    def __init__(self, *, rerank: Callable[..., Any], model: str = _DEFAULT_MODEL) -> None:
        self._rerank = rerank
        self._model = model

    @classmethod
    def from_api_key(cls, api_key: str, *, model: str = _DEFAULT_MODEL) -> "CohereReranker":
        client = ClientV2(api_key=api_key)
        return cls(rerank=client.rerank, model=model)

    @traceable(run_type="tool", name="rerank")
    def rerank(self, query: str, documents: list[str], top_k: int) -> list[RerankResult]:
        if not documents:
            raise RerankError("재정렬 입력 documents 가 비어 있음")

        try:
            response = self._rerank(
                model=self._model, query=query, documents=documents, top_n=top_k
            )
        except (ApiError, httpx.HTTPError) as exc:
            raise RerankError(f"Cohere 재정렬 호출 실패: {exc}") from exc

        return [
            RerankResult(index=item.index, score=float(item.relevance_score))
            for item in response.results
        ]

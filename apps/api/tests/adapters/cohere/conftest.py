"""Cohere 리랭킹 어댑터 테스트 인프라.

- 부모 adapters conftest 의 DB truncate(autouse)를 무력화 — 이 테스트는 DB 가 불필요
  (huggingface 서브디렉토리와 동일). 무력화하지 않으면 DB 미가용 시 단위 테스트까지 skip 된다.
- cohere_reranker: 실제 Cohere Rerank API 로 재정렬하는 계약 테스트용. 키 없거나 미가용이면
  skip(외부 서비스 게이트 — hf_embedder 와 동일 패턴).
"""

import pytest

from adapters.cohere.reranker import CohereReranker
from api.config import get_settings
from ports.reranker import RerankError


@pytest.fixture(autouse=True)
def _truncate() -> None:  # type: ignore[override]
    return None


@pytest.fixture
def cohere_reranker() -> CohereReranker:
    settings = get_settings()
    if not settings.COHERE_API_KEY:
        pytest.skip("COHERE_API_KEY 미설정 — 키 있는 환경에서만 수동 실행")
    reranker = CohereReranker.from_api_key(
        settings.COHERE_API_KEY, model=settings.COHERE_RERANK_MODEL
    )
    try:
        reranker.rerank("healthcheck", ["healthcheck document"], top_k=1)
    except RerankError as exc:
        pytest.skip(f"Cohere Rerank 미가용({settings.COHERE_RERANK_MODEL}): {exc}")
    return reranker

"""sentence-transformers 재정렬 어댑터 테스트 인프라.

- 부모 adapters conftest 의 DB truncate(autouse)를 무력화 — 이 테스트는 DB 가 불필요
  (ollama·llm 서브디렉토리와 동일). 무력화하지 않으면 DB 미가용 시 단위 테스트까지 skip 된다.
- real_reranker: 실제 모델(bge-reranker-v2-m3)로 재정렬하는 계약 테스트용. 모델이 ~2GB 라
  pre-push 마다 로드하면 push 가 느려져, 기본 skip 하고 RUN_RERANKER_CONTRACT 가 설정됐을 때만
  로드한다(인프로세스 모델은 Ollama 처럼 "서비스 미가용" 게이트가 없어 명시적 opt-in 으로 대신함).
"""

import os

import pytest

from adapters.sentence_transformers.reranker import SentenceTransformersReranker
from api.config import get_settings


@pytest.fixture(autouse=True)
def _truncate() -> None:  # type: ignore[override]
    return None


@pytest.fixture
def real_reranker() -> SentenceTransformersReranker:
    if not os.environ.get("RUN_RERANKER_CONTRACT"):
        pytest.skip("실모델 계약 테스트 — RUN_RERANKER_CONTRACT=1 일 때만 실행(모델 ~2GB 로드)")
    settings = get_settings()
    return SentenceTransformersReranker.from_model_name(
        settings.RERANKER_MODEL, device=settings.RERANKER_DEVICE
    )

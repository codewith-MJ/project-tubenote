"""Ollama 임베딩 어댑터 테스트 인프라.

- 부모 adapters conftest 의 DB truncate(autouse)를 무력화 — 이 테스트는 DB 가 불필요
  (llm 서브디렉토리와 동일). 무력화하지 않으면 DB 미가용 시 단위 테스트까지 skip 된다.
- ollama_embedder: 실제 Ollama 로 임베딩하는 계약 테스트용. 미가용이면 skip(실 인프라 게이트 —
  postgres db_engine 과 동일 패턴).
"""

import pytest

from adapters.ollama.embedder import OllamaEmbedder
from api.config import get_settings
from ports.embedder import EmbeddingError


@pytest.fixture(autouse=True)
def _truncate() -> None:  # type: ignore[override]
    return None


@pytest.fixture
def ollama_embedder() -> OllamaEmbedder:
    settings = get_settings()
    embedder = OllamaEmbedder.from_url(
        settings.OLLAMA_URL,
        model=settings.EMBEDDING_MODEL,
        dim=settings.EMBEDDING_DIM,
    )
    try:
        embedder.embed(["healthcheck"])
    except EmbeddingError as exc:
        pytest.skip(
            f"Ollama 미가용(docker compose up ollama + ollama pull {settings.EMBEDDING_MODEL} 필요): {exc}"
        )
    return embedder

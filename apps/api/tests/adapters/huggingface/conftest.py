"""Hugging Face 임베딩 어댑터 테스트 인프라.

- 부모 adapters conftest 의 DB truncate(autouse)를 무력화 — 이 테스트는 DB 가 불필요
  (ollama 서브디렉토리와 동일). 무력화하지 않으면 DB 미가용 시 단위 테스트까지 skip 된다.
- hf_embedder: 실제 HF Inference API 로 임베딩하는 계약 테스트용. 키 없거나 미가용이면
  skip(외부 서비스 게이트 — ollama_embedder 와 동일 패턴).
"""

import pytest

from adapters.huggingface.embedder import HuggingFaceEmbedder
from api.config import get_settings
from ports.embedder import EmbeddingError


@pytest.fixture(autouse=True)
def _truncate() -> None:  # type: ignore[override]
    return None


@pytest.fixture
def hf_embedder() -> HuggingFaceEmbedder:
    settings = get_settings()
    if not settings.HF_API_KEY:
        pytest.skip("HF_API_KEY 미설정 — 키 있는 환경에서만 수동 실행")
    embedder = HuggingFaceEmbedder.from_token(
        settings.HF_API_KEY,
        model=settings.HF_EMBEDDING_MODEL,
        dim=settings.EMBEDDING_DIM,
    )
    try:
        embedder.embed(["healthcheck"])
    except EmbeddingError as exc:
        pytest.skip(f"HF Inference 미가용({settings.HF_EMBEDDING_MODEL}): {exc}")
    return embedder

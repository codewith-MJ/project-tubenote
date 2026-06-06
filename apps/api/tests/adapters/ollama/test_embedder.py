"""OllamaEmbedder 테스트 — 포트 계약 + 실제 Ollama 계약(skip-if-unavailable).

단위(주입 가짜 embed): 빈 입력·개수 불일치·차원 불일치·호출 실패 → EmbeddingError 명시적
throw(사일런트 금지), model·input 매핑 검증.
계약(실제 Ollama): 입력 N개 → 벡터 N개, 각 벡터 dim==EMBEDDING_DIM.
"""

from typing import Any

import pytest

from adapters.ollama.embedder import OllamaEmbedder
from ports.embedder import EmbeddingError

_DIM = 1024


class _Response:
    """ollama EmbedResponse 의 .embeddings 만 흉내내는 가짜 응답."""

    def __init__(self, embeddings: list[list[float]]) -> None:
        self.embeddings = embeddings


def _embedder_returning(
    embeddings: list[list[float]], *, record: dict[str, Any] | None = None
) -> OllamaEmbedder:
    def fake_embed(*, model: str, input: list[str]) -> _Response:
        if record is not None:
            record["model"] = model
            record["input"] = input
        return _Response(embeddings)

    return OllamaEmbedder(embed=fake_embed, model="bge-m3", dim=_DIM)


def test_embed_empty_input_raises() -> None:
    embedder = _embedder_returning([])
    with pytest.raises(EmbeddingError):
        embedder.embed([])


def test_embed_count_mismatch_raises() -> None:
    # 입력 2개인데 응답 1개
    embedder = _embedder_returning([[0.0] * _DIM])
    with pytest.raises(EmbeddingError):
        embedder.embed(["a", "b"])


def test_embed_dim_mismatch_raises() -> None:
    embedder = _embedder_returning([[0.0] * 512])
    with pytest.raises(EmbeddingError):
        embedder.embed(["a"])


def test_embed_returns_vectors_and_passes_model_input() -> None:
    record: dict[str, Any] = {}
    embedder = _embedder_returning([[0.1] * _DIM, [0.2] * _DIM], record=record)

    vectors = embedder.embed(["가", "나"])

    assert len(vectors) == 2
    assert all(len(v) == _DIM for v in vectors)
    assert record["model"] == "bge-m3"
    assert record["input"] == ["가", "나"]


def test_embed_wraps_connection_error() -> None:
    def fake_embed(*, model: str, input: list[str]) -> Any:
        raise ConnectionError("서버 다운")

    embedder = OllamaEmbedder(embed=fake_embed, model="bge-m3", dim=_DIM)
    with pytest.raises(EmbeddingError):
        embedder.embed(["a"])


# --- 실제 Ollama 계약 (skip-if-unavailable) ---


def test_real_ollama_embeds_with_expected_dim(ollama_embedder: OllamaEmbedder) -> None:
    texts = ["안녕하세요 반갑습니다", "hello world"]
    vectors = ollama_embedder.embed(texts)
    assert len(vectors) == len(texts)
    assert all(len(v) == _DIM for v in vectors)

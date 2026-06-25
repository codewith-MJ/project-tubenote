"""HuggingFaceEmbedder 테스트 — 포트 계약 + 실제 HF Inference 계약(skip-if-unavailable).

단위(주입 가짜 feature_extraction): 빈 입력·개수 불일치·차원 불일치·shape 정규화·배치 분할·
호출 실패 → EmbeddingError 명시적 throw(사일런트 금지), from_token 배선 검증.
계약(실제 HF): 입력 N개 → 벡터 N개, 각 벡터 dim==EMBEDDING_DIM.
"""

from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from huggingface_hub.errors import HfHubHTTPError

from adapters.huggingface.embedder import HuggingFaceEmbedder
from ports.embedder import EmbeddingError

_DIM = 1024


def _embedder_returning(
    response: Any, *, dim: int = _DIM, batch_size: int = 32
) -> HuggingFaceEmbedder:
    """배치마다 고정 response 를 돌려주는 가짜 — 단일 배치 케이스용."""

    def fake_embed(text: list[str]) -> Any:
        return response

    return HuggingFaceEmbedder(
        embed=fake_embed, model="BAAI/bge-m3", dim=dim, batch_size=batch_size
    )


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


def test_embed_returns_vectors_2d_response() -> None:
    embedder = _embedder_returning([[0.1] * _DIM, [0.2] * _DIM])
    vectors = embedder.embed(["가", "나"])
    assert len(vectors) == 2
    assert all(len(v) == _DIM for v in vectors)


def test_embed_normalizes_1d_single_vector() -> None:
    # HF 가 단일 텍스트 배치를 1D(1024,) 로 squeeze 해 줄 때 [vec] 로 래핑.
    embedder = _embedder_returning([0.1] * _DIM)
    vectors = embedder.embed(["하나"])
    assert len(vectors) == 1
    assert len(vectors[0]) == _DIM


def test_embed_rejects_3d_token_level_response() -> None:
    # 토큰레벨 3D 응답은 풀링을 추측해 삼키지 않고 명시적으로 실패.
    embedder = _embedder_returning([[[0.1] * _DIM]])
    with pytest.raises(EmbeddingError):
        embedder.embed(["a"])


def test_embed_splits_into_batches_and_preserves_order() -> None:
    calls: list[list[str]] = []

    def fake_embed(text: list[str]) -> list[list[float]]:
        calls.append(list(text))
        return [[float(len(t))] * _DIM for t in text]

    embedder = HuggingFaceEmbedder(embed=fake_embed, model="BAAI/bge-m3", dim=_DIM, batch_size=2)
    vectors = embedder.embed(["a", "bb", "ccc", "dddd", "eeeee"])

    assert calls == [["a", "bb"], ["ccc", "dddd"], ["eeeee"]]
    assert len(vectors) == 5
    # 순서 보존: 각 벡터 첫 성분이 입력 길이와 일치.
    assert [v[0] for v in vectors] == [1.0, 2.0, 3.0, 4.0, 5.0]


def test_embed_wraps_http_error() -> None:
    def fake_embed(text: list[str]) -> Any:
        response = httpx.Response(status_code=401, request=httpx.Request("POST", "https://hf.test"))
        raise HfHubHTTPError("401 Unauthorized", response=response)

    embedder = HuggingFaceEmbedder(embed=fake_embed, model="BAAI/bge-m3", dim=_DIM)
    with pytest.raises(EmbeddingError):
        embedder.embed(["a"])


def test_embed_wraps_transport_error() -> None:
    def fake_embed(text: list[str]) -> Any:
        raise httpx.ConnectError("connection refused")

    embedder = HuggingFaceEmbedder(embed=fake_embed, model="BAAI/bge-m3", dim=_DIM)
    with pytest.raises(EmbeddingError):
        embedder.embed(["a"])


def test_from_token_passes_token_and_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """from_token 이 InferenceClient 에 token·model 을 전달하는지(실 연결 없이 배선만 검증)."""
    captured: dict[str, object] = {}

    def fake_client(**kwargs: object) -> object:
        captured.update(kwargs)
        # from_token 이 client.feature_extraction 을 즉시 읽으므로 속성 노출 필요.
        return SimpleNamespace(feature_extraction=lambda text: [])

    monkeypatch.setattr("adapters.huggingface.embedder.InferenceClient", fake_client)

    HuggingFaceEmbedder.from_token("secret", model="BAAI/bge-m3", dim=_DIM)

    assert captured == {"model": "BAAI/bge-m3", "token": "secret"}


# --- 실제 HF Inference 계약 (skip-if-unavailable) ---


def test_real_hf_embeds_with_expected_dim(hf_embedder: HuggingFaceEmbedder) -> None:
    texts = ["안녕하세요 반갑습니다", "hello world"]
    vectors = hf_embedder.embed(texts)
    assert len(vectors) == len(texts)
    assert all(len(v) == _DIM for v in vectors)

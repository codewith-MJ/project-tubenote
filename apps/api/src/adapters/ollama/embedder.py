"""Embedder 포트의 Ollama 구현 (기본 bge-m3, dim 1024).

공식 ollama SDK 의 client.embed(model, input) 를 호출해 EmbedResponse.embeddings 를 받는다.
테스트·버전 견고성을 위해 embed 바운드 메서드를 콜러블로 주입받는다(openai 어댑터의
create/parse 주입과 동일 패턴). 운영 배선은 from_url 이 ollama.Client 를 만들어 넘긴다.

실패는 사일런트로 삼키지 않는다(루트 절대 규칙):
- 빈 입력 / 응답 개수가 입력과 다름 / 벡터 차원이 기대(dim)와 다름 → EmbeddingError
- 서버 다운(ConnectionError) / API 오류(ollama.ResponseError) → EmbeddingError 로 wrap
"""

from collections.abc import Callable
from typing import Any

from langsmith import traceable
from ollama import Client, ResponseError

from ports.embedder import EmbeddingError

_DEFAULT_URL = "http://localhost:11434"
_DEFAULT_MODEL = "bge-m3"
_DEFAULT_DIM = 1024


class OllamaEmbedder:
    def __init__(
        self,
        *,
        embed: Callable[..., Any],
        model: str = _DEFAULT_MODEL,
        dim: int = _DEFAULT_DIM,
    ) -> None:
        self._embed = embed
        self._model = model
        self._dim = dim

    @classmethod
    def from_url(
        cls,
        url: str = _DEFAULT_URL,
        *,
        model: str = _DEFAULT_MODEL,
        dim: int = _DEFAULT_DIM,
    ) -> "OllamaEmbedder":
        client = Client(host=url)
        return cls(embed=client.embed, model=model, dim=dim)

    @traceable(run_type="embedding", name="embedding")
    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            raise EmbeddingError("임베딩 입력 텍스트가 비어 있음")
        try:
            response = self._embed(model=self._model, input=texts)
        except (ConnectionError, ResponseError) as exc:
            raise EmbeddingError(f"Ollama 임베딩 호출 실패: {exc}") from exc

        vectors = [list(vector) for vector in response.embeddings]
        if len(vectors) != len(texts):
            raise EmbeddingError(f"임베딩 개수 불일치: 입력 {len(texts)}, 응답 {len(vectors)}")
        for vector in vectors:
            if len(vector) != self._dim:
                raise EmbeddingError(f"임베딩 차원 불일치: 기대 {self._dim}, 실제 {len(vector)}")
        return vectors

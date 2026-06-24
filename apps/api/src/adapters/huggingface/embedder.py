"""Embedder 포트의 Hugging Face Inference API 구현 (기본 BAAI/bge-m3, dim 1024).

huggingface_hub.InferenceClient.feature_extraction 으로 호스팅 추론을 호출한다(배포용 —
torch·로컬 모델 불필요, ADR 0014). 테스트·버전 견고성을 위해 feature_extraction 콜러블을
주입받는다(ollama/openai 어댑터의 주입 패턴과 동일). 운영 배선은 from_token 이 InferenceClient
를 만들어 넘긴다.

큰 배치(인덱싱 시 chunk+summary 합산)는 HF Inference 페이로드/타임아웃을 넘길 수 있어
_BATCH_SIZE 단위로 나눠 호출하고 순서를 보존해 이어 붙인다.

실패는 사일런트로 삼키지 않는다(루트 절대 규칙):
- 빈 입력 / 응답 개수가 입력과 다름 / 벡터 차원이 기대(dim)와 다름 → EmbeddingError
- 예상치 못한 응답 shape(토큰레벨 3D 등) → 풀링을 추측하지 않고 EmbeddingError
- HTTP·타임아웃·전송 오류 → EmbeddingError 로 wrap
"""

from collections.abc import Callable
from typing import Any

import httpx
from huggingface_hub import InferenceClient
from huggingface_hub.errors import HfHubHTTPError, InferenceTimeoutError
from langsmith import traceable

from ports.embedder import EmbeddingError

_DEFAULT_MODEL = "BAAI/bge-m3"
_DEFAULT_DIM = 1024
_DEFAULT_BATCH_SIZE = 32


class HuggingFaceEmbedder:
    def __init__(
        self,
        *,
        embed: Callable[..., Any],
        model: str = _DEFAULT_MODEL,
        dim: int = _DEFAULT_DIM,
        batch_size: int = _DEFAULT_BATCH_SIZE,
    ) -> None:
        self._embed = embed
        self._model = model
        self._dim = dim
        self._batch_size = batch_size

    @classmethod
    def from_token(
        cls,
        token: str,
        *,
        model: str = _DEFAULT_MODEL,
        dim: int = _DEFAULT_DIM,
    ) -> "HuggingFaceEmbedder":
        client = InferenceClient(model=model, token=token)
        return cls(embed=client.feature_extraction, model=model, dim=dim)

    @traceable(run_type="embedding", name="embedding")
    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            raise EmbeddingError("임베딩 입력 텍스트가 비어 있음")

        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            vectors.extend(self._embed_batch(batch))

        if len(vectors) != len(texts):
            raise EmbeddingError(f"임베딩 개수 불일치: 입력 {len(texts)}, 응답 {len(vectors)}")
        for vector in vectors:
            if len(vector) != self._dim:
                raise EmbeddingError(f"임베딩 차원 불일치: 기대 {self._dim}, 실제 {len(vector)}")
        return vectors

    def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        try:
            response = self._embed(batch)
        except (HfHubHTTPError, InferenceTimeoutError, httpx.HTTPError) as exc:
            raise EmbeddingError(f"HF 임베딩 호출 실패: {exc}") from exc
        return self._normalize(response)

    def _normalize(self, response: Any) -> list[list[float]]:
        """feature_extraction 응답(np.ndarray 또는 list)을 list[list[float]] 로 정규화한다.

        - 2D(배치 정상) → 그대로. 1D(단일 텍스트를 HF 가 squeeze) → [vec] 로 래핑.
        - 3D 등 토큰레벨 응답은 풀링 방식을 추측해 삼키지 않고 명시적으로 실패시킨다.
        """
        raw = response.tolist() if hasattr(response, "tolist") else response
        if not isinstance(raw, list) or not raw:
            raise EmbeddingError(f"예상치 못한 임베딩 응답: {type(response).__name__}")

        first = raw[0]
        if isinstance(first, (int, float)):
            return [[float(x) for x in raw]]
        if isinstance(first, list) and (not first or isinstance(first[0], (int, float))):
            return [[float(x) for x in vector] for vector in raw]
        raise EmbeddingError("예상치 못한 임베딩 응답 shape — 2D 기대(토큰레벨 3D 미지원)")

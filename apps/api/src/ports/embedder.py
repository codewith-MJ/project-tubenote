"""임베딩 포트 (PRD 0001 §Ports).

dense 벡터만 반환한다. bge-m3 의 sparse/colbert 고급 출력은 미사용 — BM25 류 희소 검색은
별도 SparseIndex 포트가 담당한다. 구체 런타임(Ollama·TEI 등)에 application 이 직접
의존하지 않도록 이 인터페이스만 본다(Embedder 추상화로 모델·런타임 교체 가능).
"""

from typing import Protocol


class EmbeddingError(Exception):
    """임베딩 생성 실패 — 빈 입력·개수 불일치·차원 불일치·런타임 호출 실패.

    외부 의존(Ollama) 실패를 사일런트로 삼키지 않고 명시적으로 throw 하기 위한 도메인 에러.
    """


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]:
        """텍스트마다 dense 벡터 1개를 입력 순서대로 반환. len(반환) == len(texts)."""
        ...

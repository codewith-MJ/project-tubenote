"""재정렬 포트 (ADR 0001 Pluggable Reranker).

Retrieve 가 모은 후보를 query 관련도로 다시 줄 세운다. 구체 런타임(인프로세스
sentence-transformers·전용 서빙·호스팅 API 등)에 graph/application 이 직접 의존하지 않도록
이 인터페이스만 본다 — 호스팅 교체 시 어댑터 1개 + 주입 한 줄만 바뀐다(CLAUDE §6.2).

application 의 RetrievedChunk 에 의존하지 않고 documents(text)만 받는다(레이어 방향 보존).
index → 원본 chunk 매핑은 호출하는 노드 책임이다.
"""

from dataclasses import dataclass
from typing import Protocol


class RerankError(Exception):
    """재정렬 실패 — 빈 입력·점수 개수 불일치·모델 추론 호출 실패.

    외부 의존(재정렬 모델) 실패를 사일런트로 삼키지 않고 명시적으로 throw 하기 위한 도메인 에러.
    """


@dataclass(frozen=True)
class RerankResult:
    """재정렬 결과 1건. index = 입력 documents 내 원래 위치, score = query 관련도."""

    index: int
    score: float


class Reranker(Protocol):
    def rerank(self, query: str, documents: list[str], top_k: int) -> list[RerankResult]:
        """query-document 관련도로 documents 를 재정렬해 score 내림차순 상위 top_k 를 반환한다.

        index 는 입력 documents 내 위치(노드가 원본 chunk 매핑에 사용). len(반환) <= top_k.
        """
        ...

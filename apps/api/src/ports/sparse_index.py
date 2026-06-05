"""희소(sparse) 검색 포트 (PRD 0001 §Ports).

BM25 류 키워드 기반 검색을 담당한다. dense 벡터 검색은 별도 VectorStore 포트가 맡는다.
구체 구현(rank_bm25 등)에 application 이 직접 의존하지 않도록 이 인터페이스만 본다.

대상은 caption Source 만이다(요약·OCR 등은 dense 검색에 의존). 영상별 독립 인덱스를 갖는다.

실패 정책: lazy rebuild 시 주입된 provider 가 던지는 예외는 잡지 않고 그대로 전파한다.
빈 결과로 위장하지 않기 위함(루트 절대 규칙 — 사일런트 에러 실패 금지). 따라서 이 포트는
자체 에러 타입을 두지 않고, provider 의 도메인 에러(예: VectorStoreError)를 그대로 노출한다.
"""

from typing import Protocol


class SparseIndex(Protocol):
    def build(self, video_id: str, docs: list[tuple[str, str]]) -> None:
        """video_id 의 인덱스를 docs(=(chunk_id, text) 목록)로 (재)구성한다. 같은 video 재호출은 덮어쓰기."""
        ...

    def search(self, video_id: str, query: str, top_k: int) -> list[tuple[str, float]]:
        """video_id 인덱스에서 query 와 매칭되는 상위 top_k 를 (chunk_id, score) 로 score 내림차순 반환.

        해당 video 인덱스가 없으면 주입된 provider 로 lazy rebuild 후 검색한다.
        매칭(score>0)이 없으면 빈 리스트.
        """
        ...

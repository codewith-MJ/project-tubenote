"""Hybrid 검색 결과 융합 (도메인 모듈, 외부 의존 0, 순수 함수).

dense(벡터)·sparse(BM25) 각 인덱스가 돌려준 chunk_id 순위를 Reciprocal Rank Fusion
으로 하나의 순위로 합친다 (ADR 0001 / Architecture 03).

두 검색은 점수 척도가 달라(코사인 0~1 vs BM25 상한 없음) 점수를 직접 더할 수 없다.
그래서 점수 대신 각 검색에서의 '순위'만 쓴다:
- score(chunk) = Σ_i 1/(rrf_k + rank_i)   (rank 는 0-based, 인덱스별 등장 순위)
- 양쪽에 등장한 chunk 는 두 기여분이 가산되어 상위로 올라간다.
- rrf_k 는 등수 간 점수 차를 완만하게 하는 완충 상수. baseline 60 (Cormack 2009),
  Phase 2 ablation 대상이라 상수 RRF_K 로 분리한다. top_k(반환 개수)와 다른 값임에 주의.
- 정렬은 score 내림차순, 동점은 chunk_id 사전순 (같은 입력 → 항상 같은 결과, eval 안정성).

원점수(코사인·BM25 값)는 이 함수에 들어오지 않는다. 측정 시 필요하면 application
레이어가 chunk_id 로 join 해 붙인다. 이 함수는 순위로 계산 가능한 것만 반환한다.
"""

from dataclasses import dataclass, replace

RRF_K = 60


@dataclass(frozen=True)
class RankedChunk:
    """RRF 융합 후 순위·점수가 매겨진 chunk 한 건.

    측정·디버깅을 위해 총점뿐 아니라 각 인덱스에서의 순위와 기여분을 분해해 담는다.
    한쪽 인덱스에만 등장하면 그쪽 rank 는 None, contribution 은 0.0.
    """

    chunk_id: str
    score: float  # RRF 총점 (정렬 기준)
    rank: int  # 융합 후 최종 순위 (0-based)
    dense_rank: int | None  # dense 검색에서의 순위 (미등장 시 None)
    sparse_rank: int | None  # sparse 검색에서의 순위 (미등장 시 None)
    dense_contribution: float  # dense 가 총점에 보탠 양 1/(rrf_k+dense_rank), 미등장 0.0
    sparse_contribution: float  # sparse 가 총점에 보탠 양, 미등장 0.0


def reciprocal_rank_fusion(
    dense: list[str],
    sparse: list[str],
    *,
    rrf_k: int = RRF_K,
    top_k: int,
) -> list[RankedChunk]:
    """dense·sparse 순위 리스트를 RRF 로 융합해 상위 top_k 개를 반환한다."""
    dense_ranks = {chunk_id: rank for rank, chunk_id in enumerate(dense)}
    sparse_ranks = {chunk_id: rank for rank, chunk_id in enumerate(sparse)}

    candidates: list[RankedChunk] = []
    for chunk_id in dense_ranks.keys() | sparse_ranks.keys():
        d_rank = dense_ranks.get(chunk_id)
        s_rank = sparse_ranks.get(chunk_id)
        d_contribution = 1.0 / (rrf_k + d_rank) if d_rank is not None else 0.0
        s_contribution = 1.0 / (rrf_k + s_rank) if s_rank is not None else 0.0
        candidates.append(
            RankedChunk(
                chunk_id=chunk_id,
                score=d_contribution + s_contribution,
                rank=-1,  # 정렬·절단 후 replace 로 최종 순위 부여 (정렬엔 score·chunk_id 만 사용)
                dense_rank=d_rank,
                sparse_rank=s_rank,
                dense_contribution=d_contribution,
                sparse_contribution=s_contribution,
            )
        )

    candidates.sort(key=lambda c: (-c.score, c.chunk_id))

    return [replace(c, rank=rank) for rank, c in enumerate(candidates[:top_k])]

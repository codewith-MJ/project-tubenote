"""reciprocal_rank_fusion 순수 함수 테스트 (도메인, 외부 의존 0).

기대 score 는 1/(rrf_k + rank) 합을 손계산해 검증한다. rrf_k=RRF_K=60.
부동소수점은 기대값을 동일 연산 순서로 적어 정확히 일치시킨다 (근사 비교 불필요).
"""

from domain.retrieval import RRF_K, RankedChunk, reciprocal_rank_fusion


def test_rrf_k_baseline():
    """rrf_k 기본값은 ADR 0001 baseline 60."""
    assert RRF_K == 60


def test_single_index_only_dense_contributes():
    """한쪽(dense)에만 등장하면 그 인덱스 기여분만 점수가 되고, 반대쪽은 None/0.0."""
    a, b = reciprocal_rank_fusion(["a", "b"], [], top_k=10)
    assert a.chunk_id == "a"
    assert a.score == 1 / 60
    assert a.dense_rank == 0
    assert a.sparse_rank is None
    assert a.dense_contribution == 1 / 60
    assert a.sparse_contribution == 0.0
    assert b.chunk_id == "b"
    assert b.score == 1 / 61


def test_both_indexes_sum():
    """양쪽에 등장한 chunk 는 두 인덱스 기여분이 가산된다."""
    by_id = {
        rc.chunk_id: rc for rc in reciprocal_rank_fusion(["a", "b"], ["b", "a", "c"], top_k=10)
    }
    # a: dense rank0 + sparse rank1
    assert by_id["a"].score == 1 / 60 + 1 / 61
    assert by_id["a"].dense_rank == 0
    assert by_id["a"].sparse_rank == 1
    assert by_id["a"].dense_contribution == 1 / 60
    assert by_id["a"].sparse_contribution == 1 / 61
    # b: dense rank1 + sparse rank0 (a 와 동점)
    assert by_id["b"].score == 1 / 60 + 1 / 61
    # c: sparse rank2 만
    assert by_id["c"].score == 1 / 62
    assert by_id["c"].dense_rank is None
    assert by_id["c"].dense_contribution == 0.0


def test_both_beats_single():
    """양쪽 등장 chunk 가 한쪽만 등장 chunk 보다 상위에 온다."""
    result = reciprocal_rank_fusion(["x", "y"], ["x"], top_k=10)
    assert result[0].chunk_id == "x"
    assert result[0].score == 2 / 60
    assert result[1].chunk_id == "y"
    assert result[1].score == 1 / 61


def test_final_rank_assigned():
    """rank 는 융합·절단 후 최종 순위로 0-based 부여된다."""
    result = reciprocal_rank_fusion(["x", "y"], ["x"], top_k=10)
    assert result[0].rank == 0
    assert result[1].rank == 1


def test_tie_break_by_chunk_id():
    """score 동점이면 chunk_id 사전순으로 정렬 (결정적 결과)."""
    result = reciprocal_rank_fusion(["b", "a"], ["a", "b"], top_k=10)
    assert [rc.chunk_id for rc in result] == ["a", "b"]


def test_custom_rrf_k_changes_score():
    """rrf_k 를 바꾸면 점수 환산도 바뀐다 (ablation 대비)."""
    result = reciprocal_rank_fusion(["a"], [], rrf_k=10, top_k=10)
    assert result[0].score == 1 / 10


def test_top_k_truncation():
    """score 내림차순 상위 top_k 개만 반환."""
    result = reciprocal_rank_fusion(["a", "b", "c", "d"], [], top_k=2)
    assert [rc.chunk_id for rc in result] == ["a", "b"]
    assert len(result) == 2


def test_empty_inputs():
    """양쪽 모두 비면 빈 리스트."""
    assert reciprocal_rank_fusion([], [], top_k=5) == []


def test_top_k_larger_than_pool():
    """top_k 가 후보 수보다 크면 있는 만큼만 반환."""
    result = reciprocal_rank_fusion(["a"], ["b"], top_k=10)
    assert len(result) == 2
    assert all(isinstance(rc, RankedChunk) for rc in result)

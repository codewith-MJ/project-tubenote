"""Retrieval Eval 단위 테스트.

순수 함수라 그래프·외부 의존 없이 가짜 EvalCase·EvalRunRecord·RetrievedSpan 으로 검증한다.
단계 1 은 모든 지표의 밑바탕인 판정 술어 3종(_overlaps·_covered_spans·_is_relevant)을 채운다.
"""

import pytest

from eval.retrieval_eval import (
    _coverage_recall,
    _covered_spans,
    _exact_recall,
    _is_relevant,
    _mrr,
    _ndcg,
    _overlaps,
    score_retrieval,
)
from eval.schema import (
    EvalCase,
    EvalRunRecord,
    ExpectedSpan,
    RetrievalEvalError,
    RetrievedSpan,
)


def _span(start: int, end: int) -> ExpectedSpan:
    return ExpectedSpan(start_sec=start, end_sec=end)


def _chunk(chunk_id: str, start: int | None, end: int | None) -> RetrievedSpan:
    return RetrievedSpan(chunk_id=chunk_id, start_sec=start, end_sec=end)


def _case(
    *,
    case_id: str = "c1",
    video_id: str = "dQw4w9WgXcQ",
    chunk_ids: list[str] | None = None,
    spans: list[ExpectedSpan] | None = None,
) -> EvalCase:
    return EvalCase(
        case_id=case_id,
        video_id=video_id,
        question="질문",
        expected_route="factual",
        expected_chunk_ids=chunk_ids or [],
        expected_spans=spans or [],
    )


def _record(
    case_id: str,
    *,
    retrieved: list[RetrievedSpan] | None = None,
    reranked: list[RetrievedSpan] | None = None,
) -> EvalRunRecord:
    return EvalRunRecord(
        case_id=case_id,
        retrieved_spans=retrieved or [],
        reranked_spans=reranked or [],
    )


# --- _overlaps: 두 시간 구간 겹침 판정 (경계 포함) ---


def test_overlaps_true_when_ranges_intersect() -> None:
    # 청크[82,96] 과 정답[80,95] 는 82~95 에서 겹친다.
    assert _overlaps(82, 96, _span(80, 95)) is True


def test_overlaps_false_when_disjoint() -> None:
    # 청크[300,320] 은 정답[80,95] 와 전혀 안 겹친다.
    assert _overlaps(300, 320, _span(80, 95)) is False


def test_overlaps_boundary_is_inclusive() -> None:
    # 끝점만 닿아도(청크 끝=정답 시작) 겹침으로 친다(경계 포함).
    assert _overlaps(60, 80, _span(80, 95)) is True
    assert _overlaps(95, 110, _span(80, 95)) is True


def test_overlaps_tol_widens_match() -> None:
    # tol 없으면 안 닿지만(79 < 80), tol=1 이면 경계가 넓어져 겹침.
    assert _overlaps(70, 79, _span(80, 95)) is False
    assert _overlaps(70, 79, _span(80, 95), tol=1) is True


# --- _covered_spans: 청크가 덮는 정답 구간 인덱스 집합 ---


def test_covered_spans_returns_matching_indices() -> None:
    spans = [_span(80, 95), _span(200, 210)]
    # 청크[82,96] 은 span0 만 덮는다.
    assert _covered_spans(_chunk("x", 82, 96), spans, tol=0) == {0}


def test_covered_spans_one_chunk_covers_two_spans() -> None:
    spans = [_span(80, 95), _span(200, 210)]
    # 청크[80,210] 은 두 정답 구간을 동시에 덮는다(nDCG dedupe 가 필요한 상황).
    assert _covered_spans(_chunk("x", 80, 210), spans, tol=0) == {0, 1}


def test_covered_spans_empty_when_no_overlap() -> None:
    spans = [_span(80, 95), _span(200, 210)]
    assert _covered_spans(_chunk("x", 300, 320), spans, tol=0) == set()


def test_covered_spans_sparse_only_chunk_returns_empty() -> None:
    # start/end 가 None(sparse-only)이면 시간매칭 불가 → 빈 집합.
    spans = [_span(80, 95)]
    assert _covered_spans(_chunk("x", None, None), spans, tol=0) == set()


# --- _is_relevant: chunk_id 정확일치 OR 시간겹침 (이중 키) ---


def test_is_relevant_by_chunk_id_exact_match() -> None:
    case = _case(chunk_ids=["chunk-a"], spans=[])
    # 시간 없어도 chunk_id 가 정답 목록에 있으면 relevant.
    assert _is_relevant(_chunk("chunk-a", None, None), case, tol=0) is True


def test_is_relevant_by_span_overlap() -> None:
    case = _case(chunk_ids=[], spans=[_span(80, 95)])
    # chunk_id 는 안 맞지만 시간이 겹치면 relevant.
    assert _is_relevant(_chunk("other", 82, 96), case, tol=0) is True


def test_is_relevant_false_when_neither_matches() -> None:
    case = _case(chunk_ids=["chunk-a"], spans=[_span(80, 95)])
    # id 도 다르고 시간도 안 겹치면 not relevant.
    assert _is_relevant(_chunk("other", 300, 320), case, tol=0) is False


# --- _coverage_recall: 정답 구간 망라율 (헤드라인, 순위 무시) ---


def test_coverage_recall_partial() -> None:
    # 손계산: 정답 2개 중 span0 만 덮음 → 1/2 = 0.5 (플랜 §1).
    spans = [_span(80, 95), _span(200, 210)]
    chunks = [_chunk("x", 82, 96)]  # span0 만 덮음
    assert _coverage_recall(chunks, spans, k=5) == pytest.approx(0.5)


def test_coverage_recall_full_when_all_covered() -> None:
    spans = [_span(80, 95), _span(200, 210)]
    chunks = [_chunk("a", 82, 96), _chunk("b", 205, 215)]  # 둘 다 덮음
    assert _coverage_recall(chunks, spans, k=5) == pytest.approx(1.0)


def test_coverage_recall_zero_when_no_chunks() -> None:
    # 검색 0건 → 0.0 (에러 아님).
    assert _coverage_recall([], [_span(80, 95)], k=5) == 0.0


def test_coverage_recall_respects_k_cutoff() -> None:
    # span0 을 덮는 청크가 6위(top-5 밖)이면 K 절단으로 안 잡힘 → 0.0.
    spans = [_span(80, 95)]
    chunks = [_chunk(str(i), 300, 320) for i in range(5)] + [_chunk("hit", 82, 96)]
    assert _coverage_recall(chunks, spans, k=5) == 0.0
    assert _coverage_recall(chunks, spans, k=6) == pytest.approx(1.0)


# --- _exact_recall: chunk_id 정확일치 비율 (baseline 보조) ---


def test_exact_recall_partial() -> None:
    # 정답 id 2개 중 top-K 에 "a" 만 듦 → 1/2 = 0.5.
    chunks = [_chunk("a", None, None), _chunk("z", None, None)]
    assert _exact_recall(chunks, ["a", "b"], k=5) == pytest.approx(0.5)


def test_exact_recall_ignores_time_overlap() -> None:
    # 시간이 겹쳐도 chunk_id 가 다르면 exact 는 0 (id 글자 일치만).
    chunks = [_chunk("other", 82, 96)]
    assert _exact_recall(chunks, ["a"], k=5) == 0.0


# --- _mrr: 첫 정답 등수의 역수 (순위 본다, 첫 하나만) ---


def test_mrr_first_relevant_at_rank_two() -> None:
    # 손계산: 첫 relevant 가 2위 → 0.5 (플랜 §3).
    case = _case(chunk_ids=[], spans=[_span(80, 95)])
    chunks = [_chunk("miss", 300, 320), _chunk("hit", 82, 96), _chunk("x", 500, 520)]
    assert _mrr(chunks, case) == pytest.approx(0.5)


def test_mrr_first_rank_is_one() -> None:
    case = _case(chunk_ids=[], spans=[_span(80, 95)])
    assert _mrr([_chunk("hit", 82, 96)], case) == pytest.approx(1.0)


def test_mrr_zero_when_no_relevant() -> None:
    case = _case(chunk_ids=[], spans=[_span(80, 95)])
    assert _mrr([_chunk("miss", 300, 320)], case) == 0.0


# --- _ndcg: 정답을 위쪽 순위에서 많이 덮을수록 높음 (0~1) ---


def test_ndcg_hand_calc() -> None:
    # 손계산(플랜 §4): span1@1위, span0@3위 →
    # DCG = 1/log2(2) + 1/log2(4) = 1.0 + 0.5 = 1.5
    # IDCG = 1/log2(2) + 1/log2(3) = 1.6309 → nDCG ≈ 0.920
    spans = [_span(80, 95), _span(200, 210)]  # index0, index1
    chunks = [
        _chunk("r1", 200, 210),  # 1위 → span1
        _chunk("r2", 500, 520),  # 2위 → 없음
        _chunk("r3", 82, 96),  # 3위 → span0
    ]
    assert _ndcg(chunks, spans, k=5) == pytest.approx(0.920, abs=1e-3)


def test_ndcg_perfect_is_one() -> None:
    # 정답 2개가 1·2위에 차례로 → nDCG = 1.0.
    spans = [_span(80, 95), _span(200, 210)]
    chunks = [_chunk("r1", 82, 96), _chunk("r2", 205, 215)]
    assert _ndcg(chunks, spans, k=5) == pytest.approx(1.0)


def test_ndcg_one_chunk_two_spans_never_exceeds_one() -> None:
    # 한 청크[80,210]가 두 정답을 동시에 덮음 → dedupe 로 같은 순위 한 번만 합산.
    # DCG = 1/log2(2) = 1.0, IDCG = 1.6309 → nDCG ≈ 0.613 (≤ 1, dedupe 없으면 1.22 로 깨짐).
    spans = [_span(80, 95), _span(200, 210)]
    chunks = [_chunk("wide", 80, 210)]
    ndcg = _ndcg(chunks, spans, k=5)
    assert ndcg <= 1.0
    assert ndcg == pytest.approx(0.613, abs=1e-3)


def test_ndcg_zero_when_nothing_covered() -> None:
    spans = [_span(80, 95)]
    assert _ndcg([_chunk("miss", 300, 320)], spans, k=5) == 0.0


# --- score_retrieval: 케이스 N개 짝지어 채점 + 매크로 평균 (조립 본체) ---


def test_score_retrieval_macro_average_over_cases() -> None:
    # 두 케이스의 Recall 0.5, 1.0 → 매크로 평균 0.75, scored_cases=2.
    cases = [
        _case(case_id="a", spans=[_span(80, 95), _span(200, 210)]),  # span0 만 덮음 → 0.5
        _case(case_id="b", spans=[_span(80, 95)]),  # 덮음 → 1.0
    ]
    records = [
        _record("a", retrieved=[_chunk("x", 82, 96)]),
        _record("b", retrieved=[_chunk("y", 82, 96)]),
    ]

    result = score_retrieval(cases, records, k=5, use="retrieved")

    assert result.total_cases == 2
    assert result.skipped_unlabeled == 0
    assert result.coverage_recall.scored_cases == 2
    assert result.coverage_recall.mean == pytest.approx(0.75)
    assert {pc.case_id for pc in result.per_case} == {"a", "b"}


def test_score_retrieval_reindex_fallback_via_span_overlap() -> None:
    # 재인덱싱 시뮬: chunk_id 가 전부 정답 id 와 달라도 시간이 겹치면 coverage 살아남는다.
    cases = [_case(case_id="a", chunk_ids=["old-id"], spans=[_span(80, 95)])]
    records = [_record("a", retrieved=[_chunk("brand-new-id", 82, 96)])]

    result = score_retrieval(cases, records, k=5, use="retrieved")

    assert result.coverage_recall.mean == pytest.approx(1.0)  # 시간겹침으로 덮음
    assert result.exact_recall.mean == 0.0  # chunk_id 는 안 맞아 baseline 은 0


def test_score_retrieval_zero_when_no_retrieval() -> None:
    cases = [_case(case_id="a", spans=[_span(80, 95)])]
    records = [_record("a", retrieved=[])]  # 검색 0건

    result = score_retrieval(cases, records, k=5, use="retrieved")

    assert result.coverage_recall.mean == 0.0  # 0건 → 0.0 (에러 아님)
    assert result.coverage_recall.scored_cases == 1  # 분모엔 포함


def test_score_retrieval_unlabeled_case_skipped() -> None:
    # 라벨(spans·chunk_ids) 둘 다 없는 케이스 → 어떤 지표도 안 냄, per_case 엔 None 으로 남음.
    cases = [
        _case(case_id="labeled", spans=[_span(80, 95)]),
        _case(case_id="bare"),  # 라벨 없음
    ]
    records = [
        _record("labeled", retrieved=[_chunk("x", 82, 96)]),
        _record("bare", retrieved=[_chunk("y", 82, 96)]),
    ]

    result = score_retrieval(cases, records, k=5, use="retrieved")

    assert result.skipped_unlabeled == 1
    assert result.coverage_recall.scored_cases == 1  # labeled 만
    bare = next(pc for pc in result.per_case if pc.case_id == "bare")
    assert bare.coverage_recall is None
    assert bare.exact_recall is None
    assert bare.mrr is None
    assert bare.ndcg is None


def test_score_retrieval_exact_recall_only_when_chunk_ids_present() -> None:
    # chunk_ids 만 라벨된 케이스: exact_recall 만 채점, coverage/mrr/ndcg 는 None.
    cases = [_case(case_id="a", chunk_ids=["hit"])]
    records = [_record("a", retrieved=[_chunk("hit", None, None)])]

    result = score_retrieval(cases, records, k=5, use="retrieved")

    assert result.exact_recall.mean == pytest.approx(1.0)
    assert result.exact_recall.scored_cases == 1
    assert result.coverage_recall.scored_cases == 0
    assert result.coverage_recall.mean is None  # 채점 0건 → None
    assert result.mrr.mean is None
    assert result.skipped_unlabeled == 0  # chunk_ids 있으니 skip 아님


def test_score_retrieval_use_reranked_selects_reranked_spans() -> None:
    # use="reranked" 면 reranked_spans 를 본다. 여기선 retrieved 는 못 덮고 reranked 는 덮음.
    cases = [_case(case_id="a", spans=[_span(80, 95)])]
    records = [
        _record(
            "a",
            retrieved=[_chunk("miss", 300, 320)],
            reranked=[_chunk("hit", 82, 96)],
        )
    ]

    retrieved_result = score_retrieval(cases, records, k=5, use="retrieved")
    reranked_result = score_retrieval(cases, records, k=5, use="reranked")

    assert retrieved_result.coverage_recall.mean == 0.0
    assert reranked_result.coverage_recall.mean == pytest.approx(1.0)
    assert reranked_result.use == "reranked"


def test_score_retrieval_empty_reranked_view_scores_zero_not_skip() -> None:
    # reranked 가 빈 케이스(overview 우회 등) → 검색 0건으로 0.0, skip 아님.
    cases = [_case(case_id="a", spans=[_span(80, 95)])]
    records = [_record("a", retrieved=[_chunk("x", 82, 96)], reranked=[])]

    result = score_retrieval(cases, records, k=5, use="reranked")

    assert result.coverage_recall.mean == 0.0
    assert result.coverage_recall.scored_cases == 1


def test_score_retrieval_respects_k_at_aggregate_level() -> None:
    # 정답을 덮는 청크가 6위 → k=5 면 0.0, k=6 이면 1.0.
    cases = [_case(case_id="a", spans=[_span(80, 95)])]
    chunks = [_chunk(str(i), 300, 320) for i in range(5)] + [_chunk("hit", 82, 96)]
    records = [_record("a", retrieved=chunks)]

    assert score_retrieval(cases, records, k=5, use="retrieved").coverage_recall.mean == 0.0
    assert score_retrieval(
        cases, records, k=6, use="retrieved"
    ).coverage_recall.mean == pytest.approx(1.0)


# --- score_retrieval: 짝(case_id) 무결성 위반 → 명시적 throw (사일런트 실패 금지) ---


def test_score_retrieval_missing_record_raises() -> None:
    cases = [_case(case_id="a"), _case(case_id="b")]
    records = [_record("a")]  # b 결과 없음

    with pytest.raises(RetrievalEvalError):
        score_retrieval(cases, records, k=5, use="retrieved")


def test_score_retrieval_orphan_record_raises() -> None:
    cases = [_case(case_id="a")]
    records = [_record("a"), _record("z")]  # z 정답 없음

    with pytest.raises(RetrievalEvalError):
        score_retrieval(cases, records, k=5, use="retrieved")


def test_score_retrieval_duplicate_case_id_raises() -> None:
    cases = [_case(case_id="a"), _case(case_id="a")]  # 중복
    records = [_record("a")]

    with pytest.raises(RetrievalEvalError):
        score_retrieval(cases, records, k=5, use="retrieved")


def test_score_retrieval_empty_input_raises() -> None:
    with pytest.raises(RetrievalEvalError):
        score_retrieval([], [], k=5, use="retrieved")

"""EvalCase / EvalRunRecord 스키마 단위 테스트.

#48 은 expected_route 만 채점하므로 그 필드의 검증(잘못된 Route 거부)을 핵심으로 본다.
나머지 CONTEXT.md §Evaluation 필드는 정의만 하고 선택(기본값)으로 둔다(#50·#51 대비).
"""

import pytest
from pydantic import ValidationError

from eval.schema import (
    EvalCase,
    EvalRunRecord,
    ExpectedSpan,
    PerCaseRetrieval,
    RetrievalEvalResult,
    RetrievalMetricSummary,
    RetrievedSpan,
)


def test_valid_case_with_required_fields_only() -> None:
    case = EvalCase(
        case_id="c1",
        video_id="dQw4w9WgXcQ",
        question="이 영상 전체를 요약해줘",
        expected_route="overview",
    )

    assert case.expected_route == "overview"
    # 선택 필드는 기본값으로 채워진다(미채점이지만 정의는 존재).
    assert case.expected_chunk_ids == []
    assert case.expected_answer is None
    assert case.expected_anchor_sec is None
    assert case.anchor_tolerance_sec is None
    assert case.notes is None


def test_valid_case_with_optional_fields() -> None:
    case = EvalCase(
        case_id="c2",
        video_id="dQw4w9WgXcQ",
        question="3분 시점에 무슨 말을 했어?",
        expected_route="factual",
        expected_answer="...",
        expected_anchor_sec=180,
        anchor_tolerance_sec=10,
        expected_chunk_ids=["chunk-a", "chunk-b"],
        notes="앵커 정확도 검증용",
    )

    assert case.expected_route == "factual"
    assert case.expected_anchor_sec == 180
    assert case.expected_chunk_ids == ["chunk-a", "chunk-b"]


def test_invalid_expected_route_rejected() -> None:
    with pytest.raises(ValidationError):
        EvalCase(
            case_id="c3",
            video_id="dQw4w9WgXcQ",
            question="질문",
            expected_route="visual",  # Phase 1 Route 가 아님 → 거부
        )


def test_empty_question_rejected() -> None:
    with pytest.raises(ValidationError):
        EvalCase(
            case_id="c4",
            video_id="dQw4w9WgXcQ",
            question="",  # min_length=1 위반
            expected_route="factual",
        )


def test_missing_required_field_rejected() -> None:
    with pytest.raises(ValidationError):
        EvalCase(  # type: ignore[call-arg]  # expected_route 누락 검증
            case_id="c5",
            video_id="dQw4w9WgXcQ",
            question="질문",
        )


def test_run_record_defaults() -> None:
    record = EvalRunRecord(case_id="c1")

    assert record.predicted_route is None
    assert record.retrieved_chunk_ids == []
    assert record.reranked_chunk_ids == []
    assert record.answer is None
    assert record.citations == []
    assert record.langsmith_run_id is None


def test_expected_span_round_trip() -> None:
    # 정답 시간 구간(검색·앵커 채점의 1차 진실). note 는 선택.
    span = ExpectedSpan(start_sec=80, end_sec=95, note="오토파일럿 소개")
    restored = ExpectedSpan.model_validate(span.model_dump())

    assert restored == span
    assert restored.note == "오토파일럿 소개"
    assert ExpectedSpan(start_sec=200, end_sec=210).note is None


def test_retrieved_span_round_trip_including_sparse_only_none() -> None:
    # dense chunk 는 시간이 있고, sparse-only chunk 는 start/end 가 None(D-002 일관).
    dense = RetrievedSpan(chunk_id="dQw:caption:3", start_sec=82, end_sec=96)
    sparse = RetrievedSpan(chunk_id="dQw:caption:9", start_sec=None, end_sec=None)

    assert RetrievedSpan.model_validate(dense.model_dump()) == dense
    assert RetrievedSpan.model_validate(sparse.model_dump()) == sparse
    assert sparse.start_sec is None and sparse.end_sec is None


def test_case_with_expected_spans() -> None:
    case = EvalCase(
        case_id="c6",
        video_id="dQw4w9WgXcQ",
        question="오토파일럿은 누가 만들었어?",
        expected_route="factual",
        expected_spans=[ExpectedSpan(start_sec=80, end_sec=95)],
    )

    assert len(case.expected_spans) == 1
    assert case.expected_spans[0].start_sec == 80
    # 미라벨 케이스는 기본값 빈 리스트(검색 채점에서 skip 판정용).
    assert (
        EvalCase(
            case_id="c7",
            video_id="dQw4w9WgXcQ",
            question="질문",
            expected_route="factual",
        ).expected_spans
        == []
    )


def test_expectation_defaults_to_grounded() -> None:
    # expectation 미지정 시 기본 grounded(시드 3건·기존 케이스 호환).
    case = EvalCase(
        case_id="c1",
        video_id="dQw4w9WgXcQ",
        question="질문",
        expected_route="factual",
    )

    assert case.expectation == "grounded"


def test_expectation_accepts_four_values() -> None:
    for value in ("grounded", "refuse-expected", "ambiguous", "correction-expected"):
        case = EvalCase(
            case_id="c1",
            video_id="dQw4w9WgXcQ",
            question="질문",
            expected_route="factual",
            expectation=value,  # type: ignore[arg-type]
        )
        assert case.expectation == value


def test_invalid_expectation_rejected() -> None:
    with pytest.raises(ValidationError):
        EvalCase(
            case_id="c1",
            video_id="dQw4w9WgXcQ",
            question="질문",
            expected_route="factual",
            expectation="refuse",  # type: ignore[arg-type]  # 3종 외 값 거부
        )


def test_non_grounded_with_spans_rejected() -> None:
    # refuse-expected·ambiguous 는 정답 구간이 없어야 한다 → spans 채우면 로드 거부(점수 오염 차단).
    for expectation in ("refuse-expected", "ambiguous"):
        with pytest.raises(ValidationError):
            EvalCase(
                case_id="c1",
                video_id="dQw4w9WgXcQ",
                question="질문",
                expected_route="factual",
                expectation=expectation,  # type: ignore[arg-type]
                expected_spans=[ExpectedSpan(start_sec=10, end_sec=20)],
            )


def test_non_grounded_with_anchor_rejected() -> None:
    with pytest.raises(ValidationError):
        EvalCase(
            case_id="c1",
            video_id="dQw4w9WgXcQ",
            question="질문",
            expected_route="factual",
            expectation="refuse-expected",  # type: ignore[arg-type]
            expected_anchor_sec=42,
        )


def test_correction_expected_with_spans_and_anchor_allowed() -> None:
    # correction-expected 는 정정 근거 구간을 가질 수 있다(#66) — refuse·ambiguous 금지는 불변.
    case = EvalCase(
        case_id="c1",
        video_id="dQw4w9WgXcQ",
        question="질문",
        expected_route="factual",
        expectation="correction-expected",
        expected_spans=[ExpectedSpan(start_sec=10, end_sec=20)],
        expected_anchor_sec=12,
    )

    assert case.expectation == "correction-expected"
    assert case.expected_anchor_sec == 12


def test_grounded_with_spans_and_anchor_allowed() -> None:
    # grounded 는 정답 구간을 가질 수 있다(검증기가 막지 않는다).
    case = EvalCase(
        case_id="c1",
        video_id="dQw4w9WgXcQ",
        question="질문",
        expected_route="factual",
        expected_spans=[ExpectedSpan(start_sec=10, end_sec=20)],
        expected_anchor_sec=12,
    )

    assert case.expectation == "grounded"
    assert case.expected_anchor_sec == 12


def test_run_record_new_metric_fields_default_empty() -> None:
    # U4 러너가 채우기 전까지 #50 검색·앵커 필드는 기본값 빈 리스트.
    record = EvalRunRecord(case_id="c1")

    assert record.retrieved_spans == []
    assert record.reranked_spans == []
    assert record.predicted_anchor_secs == []


def test_retrieval_metric_summary_allows_none_mean() -> None:
    # 채점된 케이스가 0건이면 mean 은 None (0 나누기·가짜 0.0 회피).
    empty = RetrievalMetricSummary(scored_cases=0, mean=None)
    scored = RetrievalMetricSummary(scored_cases=3, mean=0.5)

    assert empty.mean is None
    assert RetrievalMetricSummary.model_validate(scored.model_dump()) == scored


def test_per_case_retrieval_round_trip_with_partial_none() -> None:
    # chunk_ids 만 라벨된 케이스: exact_recall 만 값, 나머지 None.
    per_case = PerCaseRetrieval(
        case_id="c1",
        video_id="dQw4w9WgXcQ",
        coverage_recall=None,
        exact_recall=1.0,
        mrr=None,
        ndcg=None,
    )

    assert PerCaseRetrieval.model_validate(per_case.model_dump()) == per_case
    assert per_case.exact_recall == 1.0
    assert per_case.coverage_recall is None


def test_retrieval_eval_result_round_trip() -> None:
    result = RetrievalEvalResult(
        k=5,
        use="retrieved",
        total_cases=2,
        skipped_unlabeled=1,
        coverage_recall=RetrievalMetricSummary(scored_cases=1, mean=0.5),
        exact_recall=RetrievalMetricSummary(scored_cases=0, mean=None),
        mrr=RetrievalMetricSummary(scored_cases=1, mean=0.5),
        ndcg=RetrievalMetricSummary(scored_cases=1, mean=0.92),
        per_case=[
            PerCaseRetrieval(
                case_id="c1",
                video_id="dQw4w9WgXcQ",
                coverage_recall=0.5,
                exact_recall=None,
                mrr=0.5,
                ndcg=0.92,
            ),
            PerCaseRetrieval(
                case_id="c2",
                video_id="dQw4w9WgXcQ",
                coverage_recall=None,
                exact_recall=None,
                mrr=None,
                ndcg=None,
            ),
        ],
    )

    assert RetrievalEvalResult.model_validate(result.model_dump()) == result
    assert result.use == "retrieved"
    assert result.coverage_recall.mean == 0.5
    assert result.exact_recall.mean is None
    assert len(result.per_case) == 2

"""EvalCase / EvalRunRecord 스키마 단위 테스트.

#48 은 expected_route 만 채점하므로 그 필드의 검증(잘못된 Route 거부)을 핵심으로 본다.
나머지 CONTEXT.md §Evaluation 필드는 정의만 하고 선택(기본값)으로 둔다(#50·#51 대비).
"""

import pytest
from pydantic import ValidationError

from eval.schema import EvalCase, EvalRunRecord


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

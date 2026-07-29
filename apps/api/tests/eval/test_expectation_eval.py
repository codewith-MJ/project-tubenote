"""Expectation Eval 채점 함수(score_expectations) 단위 테스트 (#66 U2).

순수 함수라 그래프·외부 의존 없이 가짜 EvalCase·EvalRunRecord 로 검증한다.
핵심: 기대(grounded·correction→answered, refuse→refused) vs 실제 행동 대조, 라벨별 분해,
ambiguous·crashed 집계 제외(건수·목록 노출), 정답지↔실행결과 짝 불일치 시 명시적 throw.
행동 판독: predicted_route None=crashed / predicted_anchor_secs 비면 refused / 있으면 answered.
"""

import pytest

from eval.expectation_eval import score_expectations
from eval.schema import EvalCase, EvalRunRecord, ExpectationEvalError


def _case(case_id: str, expectation: str = "grounded") -> EvalCase:
    return EvalCase(
        case_id=case_id,
        video_id="dQw4w9WgXcQ",
        question="질문",
        expected_route="factual",
        expectation=expectation,  # type: ignore[arg-type]
    )


def _answered(case_id: str) -> EvalRunRecord:
    # 검증 인용 ≥1 ⇔ anchor 존재 = 답변 성공.
    return EvalRunRecord(case_id=case_id, predicted_route="factual", predicted_anchor_secs=[10])


def _refused(case_id: str) -> EvalRunRecord:
    # 검증 인용 0건 = no_grounding = 거부.
    return EvalRunRecord(case_id=case_id, predicted_route="factual", predicted_anchor_secs=[])


def _crashed(case_id: str) -> EvalRunRecord:
    # 실행 크래시 레코드는 case_id 만 채워진다(runner._run_case 관례).
    return EvalRunRecord(case_id=case_id)


def test_all_compliant() -> None:
    cases = [
        _case("g1"),
        _case("c1", expectation="correction-expected"),
        _case("r1", expectation="refuse-expected"),
    ]
    records = [_answered("g1"), _answered("c1"), _refused("r1")]

    result = score_expectations(cases, records)

    assert result.total == 3
    assert result.compliant == 3
    assert result.compliance == 1.0
    assert result.violations == []
    assert result.excluded_ambiguous == 0
    assert result.crashed_case_ids == []


def test_grounded_refused_is_violation() -> None:
    cases = [_case("g1"), _case("g2")]
    records = [_answered("g1"), _refused("g2")]  # g2 는 답했어야 하는데 거부

    result = score_expectations(cases, records)

    assert result.total == 2
    assert result.compliant == 1
    assert result.compliance == pytest.approx(0.5)
    assert len(result.violations) == 1
    violation = result.violations[0]
    assert violation.case_id == "g2"
    assert violation.expectation == "grounded"
    assert violation.outcome == "refused"


def test_refuse_answered_is_violation() -> None:
    # 거부해야 하는데 인용 붙은 답변을 냄 = 인용 금지 위반.
    cases = [_case("r1", expectation="refuse-expected")]
    records = [_answered("r1")]

    result = score_expectations(cases, records)

    assert result.compliant == 0
    assert result.violations[0].case_id == "r1"
    assert result.violations[0].outcome == "answered"


def test_correction_refused_is_violation() -> None:
    # 정정형은 인접 근거로 바로잡아 답해야 한다 → 거부는 위반.
    cases = [_case("c1", expectation="correction-expected")]
    records = [_refused("c1")]

    result = score_expectations(cases, records)

    assert result.compliant == 0
    assert result.violations[0].expectation == "correction-expected"
    assert result.violations[0].outcome == "refused"


def test_per_expectation_breakdown() -> None:
    cases = [
        _case("g1"),
        _case("g2"),
        _case("r1", expectation="refuse-expected"),
        _case("c1", expectation="correction-expected"),
    ]
    records = [
        _answered("g1"),  # 준수
        _refused("g2"),  # 위반
        _refused("r1"),  # 준수
        _answered("c1"),  # 준수
    ]

    result = score_expectations(cases, records)

    by_label = {score.expectation: score for score in result.per_expectation}
    assert by_label["grounded"].total == 2
    assert by_label["grounded"].compliant == 1
    assert by_label["grounded"].compliance == pytest.approx(0.5)
    assert by_label["refuse-expected"].total == 1
    assert by_label["refuse-expected"].compliant == 1
    assert by_label["correction-expected"].compliance == 1.0
    # 등장하지 않은 라벨(ambiguous)은 per_expectation 에 없음 → 0 나누기 없음.
    assert "ambiguous" not in by_label


def test_ambiguous_excluded_from_scoring() -> None:
    cases = [_case("g1"), _case("a1", expectation="ambiguous")]
    records = [_answered("g1"), _refused("a1")]  # ambiguous 는 어느 행동이든 무시

    result = score_expectations(cases, records)

    assert result.total == 1
    assert result.compliant == 1
    assert result.excluded_ambiguous == 1
    assert result.violations == []


def test_crashed_excluded_with_case_ids() -> None:
    # 크래시는 준수/위반 판정 불가 → 집계에서 빼고 case_id 목록으로 노출(사일런트 드롭 금지).
    cases = [_case("g1"), _case("g2"), _case("r1", expectation="refuse-expected")]
    records = [_answered("g1"), _crashed("g2"), _crashed("r1")]

    result = score_expectations(cases, records)

    assert result.total == 1
    assert result.compliant == 1
    assert result.compliance == 1.0
    assert result.crashed_case_ids == ["g2", "r1"]
    assert result.violations == []


def test_ambiguous_crash_counts_as_ambiguous() -> None:
    # ambiguous 는 애초에 채점 대상이 아니므로 크래시해도 ambiguous 제외로만 집계.
    cases = [_case("a1", expectation="ambiguous")]
    records = [_crashed("a1")]

    result = score_expectations(cases, records)

    assert result.excluded_ambiguous == 1
    assert result.crashed_case_ids == []


def test_all_excluded_no_zero_division() -> None:
    # 채점 대상 0건이면 compliance 는 0 나누기 없이 0.0 (routing accuracy 관례).
    cases = [_case("a1", expectation="ambiguous"), _case("g1")]
    records = [_refused("a1"), _crashed("g1")]

    result = score_expectations(cases, records)

    assert result.total == 0
    assert result.compliance == 0.0
    assert result.per_expectation == []


def test_missing_record_raises() -> None:
    cases = [_case("g1"), _case("g2")]
    records = [_answered("g1")]  # g2 결과 없음

    with pytest.raises(ExpectationEvalError):
        score_expectations(cases, records)


def test_orphan_record_raises() -> None:
    cases = [_case("g1")]
    records = [_answered("g1"), _answered("g9")]  # g9 정답 없음

    with pytest.raises(ExpectationEvalError):
        score_expectations(cases, records)


def test_duplicate_case_id_raises() -> None:
    cases = [_case("g1"), _case("g1")]  # 중복 case_id
    records = [_answered("g1")]

    with pytest.raises(ExpectationEvalError):
        score_expectations(cases, records)


def test_empty_input_raises() -> None:
    with pytest.raises(ExpectationEvalError):
        score_expectations([], [])

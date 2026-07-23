"""Routing Eval 채점 함수(score_routing) 단위 테스트.

순수 함수라 그래프·외부 의존 없이 가짜 EvalCase·EvalRunRecord 로 검증한다.
핵심: expected vs predicted 비교 정확도, route별 분해, 크래시(None) 분리 집계,
정답지↔실행결과 짝 불일치 시 명시적 throw.
"""

import pytest

from eval.routing_eval import score_routing
from eval.schema import EvalCase, EvalRunRecord, RoutingEvalError


def _case(case_id: str, expected_route: str, expectation: str = "grounded") -> EvalCase:
    return EvalCase(
        case_id=case_id,
        video_id="dQw4w9WgXcQ",
        question="질문",
        expected_route=expected_route,  # type: ignore[arg-type]
        expectation=expectation,  # type: ignore[arg-type]
    )


def _record(case_id: str, predicted_route: str | None) -> EvalRunRecord:
    return EvalRunRecord(case_id=case_id, predicted_route=predicted_route)  # type: ignore[arg-type]


def test_all_correct() -> None:
    cases = [_case("c1", "factual"), _case("c2", "overview")]
    records = [_record("c1", "factual"), _record("c2", "overview")]

    result = score_routing(cases, records)

    assert result.total == 2
    assert result.correct == 2
    assert result.errors == 0
    assert result.accuracy == 1.0
    assert result.mismatches == []


def test_partial_accuracy_and_mismatch_detail() -> None:
    cases = [_case("c1", "factual"), _case("c2", "overview"), _case("c3", "overview")]
    records = [
        _record("c1", "overview"),  # 오답
        _record("c2", "overview"),  # 정답
        _record("c3", "overview"),  # 정답
    ]

    result = score_routing(cases, records)

    assert result.total == 3
    assert result.correct == 2
    assert result.accuracy == pytest.approx(2 / 3)
    assert len(result.mismatches) == 1
    mismatch = result.mismatches[0]
    assert mismatch.case_id == "c1"
    assert mismatch.expected_route == "factual"
    assert mismatch.predicted_route == "overview"


def test_per_route_breakdown() -> None:
    cases = [
        _case("c1", "factual"),
        _case("c2", "factual"),
        _case("c3", "overview"),
        _case("c4", "overview"),
    ]
    records = [
        _record("c1", "factual"),  # factual 정답
        _record("c2", "overview"),  # factual 오답
        _record("c3", "overview"),  # overview 정답
        _record("c4", "overview"),  # overview 정답
    ]

    result = score_routing(cases, records)

    by_route = {rs.route: rs for rs in result.per_route}
    assert by_route["factual"].total == 2
    assert by_route["factual"].correct == 1
    assert by_route["factual"].accuracy == pytest.approx(0.5)
    assert by_route["overview"].total == 2
    assert by_route["overview"].correct == 2
    assert by_route["overview"].accuracy == 1.0


def test_single_route_dataset_no_zero_division() -> None:
    # 정답지에 overview 만 등장 → factual 은 per_route 에서 빠지고 0 나누기 없음.
    cases = [_case("c1", "overview"), _case("c2", "overview")]
    records = [_record("c1", "overview"), _record("c2", "factual")]

    result = score_routing(cases, records)

    routes = {rs.route for rs in result.per_route}
    assert routes == {"overview"}
    assert result.accuracy == pytest.approx(0.5)


def test_none_prediction_counts_as_error_and_failure() -> None:
    cases = [_case("c1", "factual"), _case("c2", "overview")]
    records = [_record("c1", None), _record("c2", "overview")]  # c1 실행 크래시

    result = score_routing(cases, records)

    assert result.total == 2  # 크래시도 분모에 포함
    assert result.correct == 1
    assert result.errors == 1
    assert result.accuracy == pytest.approx(0.5)
    assert len(result.mismatches) == 1
    assert result.mismatches[0].case_id == "c1"
    assert result.mismatches[0].predicted_route is None


def test_ambiguous_excluded_from_scoring() -> None:
    # ambiguous 는 의도가 불명 → 채점 분모·per_route·정확도에서 빠지고 건수만 노출된다.
    cases = [
        _case("c1", "factual"),
        _case("c2", "overview"),
        _case("c3", "factual", expectation="ambiguous"),  # best-effort route, 채점 제외
    ]
    records = [
        _record("c1", "factual"),  # 정답
        _record("c2", "overview"),  # 정답
        _record("c3", "overview"),  # 빗나갔지만 ambiguous 라 무시
    ]

    result = score_routing(cases, records)

    assert result.total == 2  # ambiguous 1건 제외
    assert result.correct == 2
    assert result.accuracy == 1.0
    assert result.excluded_ambiguous == 1
    assert result.mismatches == []  # c3 는 제외라 틀린 케이스 목록에도 없음
    routes = {rs.route for rs in result.per_route}
    assert routes == {
        "factual",
        "overview",
    }  # ambiguous 의 best-effort route 는 per_route 에 안 잡힘
    assert {rs.total for rs in result.per_route if rs.route == "factual"} == {1}


def test_refuse_expected_included_in_scoring() -> None:
    # refuse-expected·correction-expected 는 의도가 명확 → 라우팅 채점에 포함된다(답 부재·전제 오류와 무관).
    cases = [
        _case("c1", "factual", expectation="refuse-expected"),
        _case("c2", "overview"),
        _case("c3", "factual", expectation="correction-expected"),
    ]
    records = [
        _record("c1", "factual"),  # 의도(factual)는 맞힘 → 정답
        _record("c2", "overview"),
        _record("c3", "factual"),  # 의도(factual)는 맞힘 → 정답
    ]

    result = score_routing(cases, records)

    assert result.total == 3  # refuse-expected·correction-expected 도 분모 포함
    assert result.correct == 3
    assert result.excluded_ambiguous == 0


def test_all_ambiguous_no_zero_division() -> None:
    # 전부 ambiguous 면 채점 대상 0건 → accuracy 0 나누기 없이 0.0.
    cases = [_case("c1", "factual", expectation="ambiguous")]
    records = [_record("c1", "overview")]

    result = score_routing(cases, records)

    assert result.total == 0
    assert result.correct == 0
    assert result.excluded_ambiguous == 1
    assert result.accuracy == 0.0
    assert result.per_route == []


def test_missing_record_raises() -> None:
    cases = [_case("c1", "factual"), _case("c2", "overview")]
    records = [_record("c1", "factual")]  # c2 결과 없음

    with pytest.raises(RoutingEvalError):
        score_routing(cases, records)


def test_orphan_record_raises() -> None:
    cases = [_case("c1", "factual")]
    records = [_record("c1", "factual"), _record("c9", "overview")]  # c9 정답 없음

    with pytest.raises(RoutingEvalError):
        score_routing(cases, records)


def test_duplicate_case_id_raises() -> None:
    cases = [_case("c1", "factual"), _case("c1", "overview")]  # 중복 case_id
    records = [_record("c1", "factual")]

    with pytest.raises(RoutingEvalError):
        score_routing(cases, records)


def test_empty_input_raises() -> None:
    with pytest.raises(RoutingEvalError):
        score_routing([], [])

"""Routing Eval 마크다운 리포트(format_routing_report) 단위 테스트.

리포트는 순수 문자열 생성(I/O 없음). 전체 정확도·route별 행·틀린 case_id 가 글에 드러나야 한다.
"""

from eval.report import format_routing_report
from eval.schema import RouteScore, RoutingEvalResult, RoutingMismatch


def _result() -> RoutingEvalResult:
    return RoutingEvalResult(
        total=3,
        correct=2,
        errors=1,
        accuracy=2 / 3,
        per_route=[
            RouteScore(route="factual", total=1, correct=0, accuracy=0.0),
            RouteScore(route="overview", total=2, correct=2, accuracy=1.0),
        ],
        mismatches=[
            RoutingMismatch(case_id="c1", expected_route="factual", predicted_route=None),
        ],
    )


def test_report_contains_overall_accuracy_and_errors() -> None:
    report = format_routing_report(_result())

    assert "66" in report  # 2/3 ≈ 66.7% — 퍼센트 표기
    assert "3" in report  # total
    # 크래시(errors)는 분리 표기되어야 한다.
    assert "errors" in report.lower() or "에러" in report or "크래시" in report


def test_report_contains_per_route_rows() -> None:
    report = format_routing_report(_result())

    assert "factual" in report
    assert "overview" in report


def test_report_lists_mismatch_case_ids() -> None:
    report = format_routing_report(_result())

    assert "c1" in report


def test_report_handles_no_mismatches() -> None:
    clean = RoutingEvalResult(
        total=2,
        correct=2,
        errors=0,
        accuracy=1.0,
        per_route=[RouteScore(route="overview", total=2, correct=2, accuracy=1.0)],
        mismatches=[],
    )

    # 틀린 케이스가 없어도 깨지지 않고 문자열을 만든다.
    report = format_routing_report(clean)
    assert isinstance(report, str)
    assert len(report) > 0

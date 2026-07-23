"""Eval 마크다운 리포트(routing·retrieval·anchor·expectation) 단위 테스트.

리포트는 순수 문자열 생성(I/O 없음). 전체 지표·per-route/per-video 행·per-case 분해가 글에
드러나야 한다. 미채점(None)·미라벨은 깨지지 않고 placeholder 로 표기돼야 한다.
"""

from eval.report import (
    format_anchor_report,
    format_expectation_report,
    format_retrieval_report,
    format_routing_report,
)
from eval.schema import (
    AnchorEvalResult,
    ExpectationEvalResult,
    ExpectationScore,
    ExpectationViolation,
    PerCaseAnchor,
    PerCaseRetrieval,
    RetrievalEvalResult,
    RetrievalMetricSummary,
    RouteAnchorScore,
    RouteScore,
    RoutingEvalResult,
    RoutingMismatch,
)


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


def test_report_shows_excluded_ambiguous() -> None:
    result = RoutingEvalResult(
        total=2,
        correct=2,
        errors=0,
        accuracy=1.0,
        per_route=[RouteScore(route="overview", total=2, correct=2, accuracy=1.0)],
        mismatches=[],
        excluded_ambiguous=3,
    )

    report = format_routing_report(result)

    # 채점에서 제외한 ambiguous 건수가 분리 표기되어야 한다.
    assert "ambiguous" in report.lower() or "제외" in report
    assert "3" in report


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


# --- Retrieval 리포트 -----------------------------------------------------------


def _retrieval_result() -> RetrievalEvalResult:
    """라벨된 케이스 1건 + 미라벨 1건(서로 다른 video)."""
    return RetrievalEvalResult(
        k=50,
        use="retrieved",
        total_cases=2,
        skipped_unlabeled=1,
        coverage_recall=RetrievalMetricSummary(scored_cases=1, mean=0.5),
        exact_recall=RetrievalMetricSummary(scored_cases=0, mean=None),
        mrr=RetrievalMetricSummary(scored_cases=1, mean=1.0),
        ndcg=RetrievalMetricSummary(scored_cases=1, mean=0.5),
        per_case=[
            PerCaseRetrieval(
                case_id="c1",
                video_id="vid-aaa",
                coverage_recall=0.5,
                exact_recall=None,
                mrr=1.0,
                ndcg=0.5,
            ),
            PerCaseRetrieval(
                case_id="c2",
                video_id="vid-bbb",
                coverage_recall=None,
                exact_recall=None,
                mrr=None,
                ndcg=None,
            ),
        ],
    )


def test_format_retrieval_report_renders_summary_and_per_case() -> None:
    report = format_retrieval_report(_retrieval_result())

    assert "Retrieval" in report
    assert "50" in report  # K 노출 (헤더)
    assert "0.500" in report  # coverage_recall mean (소수 3자리)
    # per-case·per-video 표에 두 video 모두 드러난다.
    assert "vid-aaa" in report
    assert "vid-bbb" in report
    assert "c1" in report
    assert "c2" in report
    # 미라벨/미채점은 placeholder(—)로.
    assert "—" in report


def test_format_retrieval_report_handles_none_mean() -> None:
    empty = RetrievalEvalResult(
        k=50,
        use="retrieved",
        total_cases=1,
        skipped_unlabeled=1,
        coverage_recall=RetrievalMetricSummary(scored_cases=0, mean=None),
        exact_recall=RetrievalMetricSummary(scored_cases=0, mean=None),
        mrr=RetrievalMetricSummary(scored_cases=0, mean=None),
        ndcg=RetrievalMetricSummary(scored_cases=0, mean=None),
        per_case=[
            PerCaseRetrieval(
                case_id="c1",
                video_id="vid-aaa",
                coverage_recall=None,
                exact_recall=None,
                mrr=None,
                ndcg=None,
            ),
        ],
    )

    # 전 지표가 미채점이어도 깨지지 않고 placeholder 로 문자열을 만든다.
    report = format_retrieval_report(empty)
    assert isinstance(report, str)
    assert "—" in report


# --- Anchor 리포트 --------------------------------------------------------------


def _anchor_result() -> AnchorEvalResult:
    """라벨된 hit 1건 + 미라벨 skipped 1건."""
    return AnchorEvalResult(
        total_cases=2,
        labeled=2,
        skipped_unlabeled=1,
        hits=1,
        misses=1,
        errors=0,
        hit_rate=0.5,
        per_route=[
            RouteAnchorScore(route="factual", labeled=2, hits=1, errors=0, hit_rate=0.5),
        ],
        per_case=[
            PerCaseAnchor(
                case_id="c1",
                video_id="vid-aaa",
                expected_route="factual",
                expected_anchor_sec=100,
                predicted_anchor_secs=[102],
                tolerance_sec=5,
                outcome="hit",
            ),
            PerCaseAnchor(
                case_id="c2",
                video_id="vid-bbb",
                expected_route="overview",
                expected_anchor_sec=None,
                predicted_anchor_secs=[],
                tolerance_sec=None,
                outcome="skipped",
            ),
        ],
    )


def test_format_anchor_report_renders_hit_rate_and_outcomes() -> None:
    report = format_anchor_report(_anchor_result())

    assert "50" in report  # hit_rate 50.0%
    assert "errors" in report.lower() or "에러" in report
    assert "factual" in report  # per-route 행
    assert "vid-aaa" in report
    assert "vid-bbb" in report
    # 미라벨 케이스는 placeholder 로 드러난다(기대 anchor 없음).
    assert "미라벨" in report or "—" in report


def test_format_anchor_report_handles_none_hit_rate() -> None:
    unlabeled = AnchorEvalResult(
        total_cases=1,
        labeled=0,
        skipped_unlabeled=1,
        hits=0,
        misses=0,
        errors=0,
        hit_rate=None,
        per_route=[],
        per_case=[
            PerCaseAnchor(
                case_id="c1",
                video_id="vid-aaa",
                expected_route="overview",
                expected_anchor_sec=None,
                predicted_anchor_secs=[],
                tolerance_sec=None,
                outcome="skipped",
            ),
        ],
    )

    # 라벨 0건(hit_rate=None)이어도 깨지지 않고 placeholder 로 문자열을 만든다.
    report = format_anchor_report(unlabeled)
    assert isinstance(report, str)
    assert "—" in report


# --- Expectation 리포트 ---------------------------------------------------------


def _expectation_result() -> ExpectationEvalResult:
    """위반 1건 + ambiguous 제외 1건 + 크래시 제외 1건."""
    return ExpectationEvalResult(
        total=3,
        compliant=2,
        compliance=2 / 3,
        per_expectation=[
            ExpectationScore(expectation="grounded", total=2, compliant=1, compliance=0.5),
            ExpectationScore(expectation="refuse-expected", total=1, compliant=1, compliance=1.0),
        ],
        violations=[
            ExpectationViolation(case_id="g2", expectation="grounded", outcome="refused"),
        ],
        excluded_ambiguous=1,
        crashed_case_ids=["x1"],
    )


def test_format_expectation_report_renders_compliance_and_breakdown() -> None:
    report = format_expectation_report(_expectation_result())

    assert "Expectation Eval 리포트" in report
    assert "66" in report  # 2/3 ≈ 66.7% — 준수율 퍼센트 표기
    # 라벨별 분해 행이 드러난다.
    assert "grounded" in report
    assert "refuse-expected" in report
    # 위반 케이스 표에 case_id·실제 행동이 드러난다.
    assert "g2" in report
    assert "refused" in report
    # 제외 건수·크래시 case_id 가 분리 표기된다.
    assert "ambiguous" in report.lower() or "제외" in report
    assert "x1" in report


def test_format_expectation_report_handles_no_violations() -> None:
    clean = ExpectationEvalResult(
        total=1,
        compliant=1,
        compliance=1.0,
        per_expectation=[
            ExpectationScore(expectation="grounded", total=1, compliant=1, compliance=1.0),
        ],
        violations=[],
        excluded_ambiguous=0,
        crashed_case_ids=[],
    )

    # 위반·크래시가 없어도 깨지지 않고 문자열을 만든다.
    report = format_expectation_report(clean)
    assert isinstance(report, str)
    assert "100.0%" in report

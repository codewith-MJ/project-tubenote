"""Anchor Eval 단위 테스트.

순수 함수라 그래프·외부 의존 없이 가짜 EvalCase·EvalRunRecord 로 검증한다. anchor 적중은
"예측 점프 시각(predicted_anchor_secs) 중 하나라도 정답 시각(expected_anchor_sec) 허용오차 안에
드나"로 판정한다 — 라벨된 케이스만 채점, 미라벨은 skip, 답변 났는데 anchor 0건은 error 로 분리.
"""

from typing import get_args

import pytest

from domain.routing import Route
from eval.anchor_eval import DEFAULT_ANCHOR_TOLERANCE_SEC, score_anchors
from eval.schema import AnchorEvalError, EvalCase, EvalRunRecord


def _case(
    *,
    case_id: str = "c1",
    video_id: str = "dQw4w9WgXcQ",
    route: Route = "factual",
    anchor_sec: int | None = None,
    tolerance_sec: int | None = None,
) -> EvalCase:
    return EvalCase(
        case_id=case_id,
        video_id=video_id,
        question="질문",
        expected_route=route,
        expected_anchor_sec=anchor_sec,
        anchor_tolerance_sec=tolerance_sec,
    )


def _record(
    case_id: str,
    *,
    preds: list[int] | None = None,
    answer: str | None = None,
) -> EvalRunRecord:
    return EvalRunRecord(
        case_id=case_id,
        predicted_anchor_secs=preds or [],
        answer=answer,
    )


# --- 적중 판정: 경계 inclusive · 다중 예측 · 폴백 우선순위 ---


def test_hit_when_pred_within_tolerance() -> None:
    # 정답 84, tol=5, 예측 85 → |85-84|=1 ≤ 5 → hit.
    result = score_anchors(
        [_case(anchor_sec=84, tolerance_sec=5)], [_record("c1", preds=[85], answer="답")]
    )
    assert result.hits == 1
    assert result.hit_rate == 1.0
    assert result.per_case[0].outcome == "hit"


def test_hit_boundary_is_inclusive() -> None:
    # |89-84| == tol(5) → 경계 포함이라 hit.
    result = score_anchors(
        [_case(anchor_sec=84, tolerance_sec=5)], [_record("c1", preds=[89], answer="답")]
    )
    assert result.per_case[0].outcome == "hit"


def test_miss_just_outside_tolerance() -> None:
    # |90-84| == 6 > tol(5) → miss.
    result = score_anchors(
        [_case(anchor_sec=84, tolerance_sec=5)], [_record("c1", preds=[90], answer="답")]
    )
    assert result.hits == 0
    assert result.misses == 1
    assert result.hit_rate == 0.0
    assert result.per_case[0].outcome == "miss"


def test_hit_when_any_of_multiple_preds_matches() -> None:
    # 여러 예측 중 하나만 맞아도 hit (관대): 210 은 빗나가도 85 가 맞음.
    result = score_anchors(
        [_case(anchor_sec=84, tolerance_sec=5)], [_record("c1", preds=[210, 85], answer="답")]
    )
    assert result.per_case[0].outcome == "hit"


def test_case_tolerance_overrides_default() -> None:
    # 케이스 자기 tol=20 이면 DEFAULT(5) 대신 그걸 쓴다 → |100-84|=16 ≤ 20 → hit.
    result = score_anchors(
        [_case(anchor_sec=84, tolerance_sec=20)], [_record("c1", preds=[100], answer="답")]
    )
    assert result.per_case[0].outcome == "hit"
    assert result.per_case[0].tolerance_sec == 20


def test_default_tolerance_applies_when_case_tolerance_none() -> None:
    # 케이스가 tol 미지정 → DEFAULT_ANCHOR_TOLERANCE_SEC 적용. 그 경계에서 hit/miss 갈림.
    at_edge = score_anchors(
        [_case(anchor_sec=84, tolerance_sec=None)],
        [_record("c1", preds=[84 + DEFAULT_ANCHOR_TOLERANCE_SEC], answer="답")],
    )
    assert at_edge.per_case[0].tolerance_sec == DEFAULT_ANCHOR_TOLERANCE_SEC
    assert at_edge.per_case[0].outcome == "hit"

    just_over = score_anchors(
        [_case(anchor_sec=84, tolerance_sec=None)],
        [_record("c1", preds=[84 + DEFAULT_ANCHOR_TOLERANCE_SEC + 1], answer="답")],
    )
    assert just_over.per_case[0].outcome == "miss"


# --- 분류: skipped(미라벨) · error(답변 났는데 anchor 0건) · miss(답변·anchor 둘 다 없음) ---


def test_unlabeled_case_is_skipped() -> None:
    # expected_anchor_sec 미라벨 → skipped, labeled·hit_rate 분모에서 빠짐.
    result = score_anchors([_case(anchor_sec=None)], [_record("c1", preds=[85], answer="답")])
    assert result.labeled == 0
    assert result.skipped_unlabeled == 1
    assert result.hit_rate is None
    assert result.per_case[0].outcome == "skipped"
    assert result.per_case[0].tolerance_sec is None


def test_error_when_answer_present_but_no_anchors() -> None:
    # 답변은 났는데 anchor 0건 → 도출 실패 = error (miss 와 분리).
    result = score_anchors(
        [_case(anchor_sec=84, tolerance_sec=5)], [_record("c1", preds=[], answer="답은 났음")]
    )
    assert result.errors == 1
    assert result.misses == 0
    assert result.labeled == 1  # errors 도 분모 포함
    assert result.hit_rate == 0.0
    assert result.per_case[0].outcome == "error"


def test_miss_when_no_answer_and_no_anchors() -> None:
    # 답변도 anchor 도 없음(크래시·근거0 조기종료) → error 아닌 miss.
    result = score_anchors(
        [_case(anchor_sec=84, tolerance_sec=5)], [_record("c1", preds=[], answer=None)]
    )
    assert result.errors == 0
    assert result.misses == 1
    assert result.per_case[0].outcome == "miss"


def test_empty_string_answer_counts_as_no_answer() -> None:
    # 빈 문자열 answer 는 falsy → no-answer 취급 → preds 없으면 error 아닌 miss.
    result = score_anchors(
        [_case(anchor_sec=84, tolerance_sec=5)], [_record("c1", preds=[], answer="")]
    )
    assert result.errors == 0
    assert result.per_case[0].outcome == "miss"


# --- 집계: hit_rate 분모(errors 포함) · labeled==0 · 불변식 ---


def test_hit_rate_denominator_includes_errors() -> None:
    # labeled 3 = hit1 + miss1 + error1 → hit_rate = 1/3.
    cases = [
        _case(case_id="c1", anchor_sec=84, tolerance_sec=5),
        _case(case_id="c2", anchor_sec=84, tolerance_sec=5),
        _case(case_id="c3", anchor_sec=84, tolerance_sec=5),
    ]
    records = [
        _record("c1", preds=[85], answer="답"),  # hit
        _record("c2", preds=[200], answer="답"),  # miss
        _record("c3", preds=[], answer="답"),  # error
    ]
    result = score_anchors(cases, records)
    assert (result.hits, result.misses, result.errors) == (1, 1, 1)
    assert result.labeled == 3
    assert result.hit_rate == pytest.approx(1 / 3)


def test_hit_rate_none_when_all_unlabeled() -> None:
    # 라벨된 케이스 0건이면 hit_rate None (가짜 0.0 회피).
    result = score_anchors(
        [_case(case_id="c1", anchor_sec=None), _case(case_id="c2", anchor_sec=None)],
        [_record("c1"), _record("c2")],
    )
    assert result.labeled == 0
    assert result.skipped_unlabeled == 2
    assert result.hit_rate is None
    assert result.per_route == []


def test_aggregate_invariants_hold() -> None:
    cases = [
        _case(case_id="c1", anchor_sec=84, tolerance_sec=5),  # hit
        _case(case_id="c2", anchor_sec=84, tolerance_sec=5),  # error
        _case(case_id="c3", anchor_sec=None),  # skipped
    ]
    records = [
        _record("c1", preds=[85], answer="답"),
        _record("c2", preds=[], answer="답"),
        _record("c3", preds=[85], answer="답"),
    ]
    result = score_anchors(cases, records)
    assert result.labeled == result.hits + result.misses + result.errors
    assert result.total_cases == result.labeled + result.skipped_unlabeled
    assert result.total_cases == 3


# --- route 별 분해 ---


def test_per_route_breakdown_groups_by_expected_route() -> None:
    cases = [
        _case(case_id="c1", route="factual", anchor_sec=84, tolerance_sec=5),  # hit
        _case(case_id="c2", route="factual", anchor_sec=84, tolerance_sec=5),  # miss
        _case(case_id="c3", route="overview", anchor_sec=84, tolerance_sec=5),  # hit
    ]
    records = [
        _record("c1", preds=[85], answer="답"),
        _record("c2", preds=[300], answer="답"),
        _record("c3", preds=[85], answer="답"),
    ]
    result = score_anchors(cases, records)

    by_route = {r.route: r for r in result.per_route}
    assert by_route["factual"].labeled == 2
    assert by_route["factual"].hits == 1
    assert by_route["factual"].hit_rate == 0.5
    assert by_route["overview"].labeled == 1
    assert by_route["overview"].hit_rate == 1.0
    # get_args(Route) 순서로 결정적 — 등장한 route 만, 그 순서대로.
    order = [r for r in get_args(Route) if r in {"factual", "overview"}]
    assert [r.route for r in result.per_route] == order


# --- 짝검증: 빈 입력 · missing · orphan · 중복 ---


def test_empty_input_raises() -> None:
    with pytest.raises(AnchorEvalError):
        score_anchors([], [])
    with pytest.raises(AnchorEvalError):
        score_anchors([_case()], [])


def test_missing_record_raises() -> None:
    with pytest.raises(AnchorEvalError, match="c2"):
        score_anchors(
            [_case(case_id="c1"), _case(case_id="c2")],
            [_record("c1")],
        )


def test_orphan_record_raises() -> None:
    with pytest.raises(AnchorEvalError, match="c9"):
        score_anchors([_case(case_id="c1")], [_record("c1"), _record("c9")])


def test_duplicate_case_id_raises() -> None:
    with pytest.raises(AnchorEvalError):
        score_anchors([_case(case_id="c1"), _case(case_id="c1")], [_record("c1")])

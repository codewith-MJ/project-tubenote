"""Anchor Eval — 답변 인용의 점프 시각(anchor_sec)이 정답 시각 허용오차 안에 드는지 채점.

LLM 없이(순수 함수, 외부 의존 0) 정답지(list[EvalCase])와 실행결과(list[EvalRunRecord])를 case_id 로
짝지어 anchor 적중을 낸다. 예측 점프 시각(predicted_anchor_secs) 중 *하나라도* 정답 시각
(expected_anchor_sec) 허용오차 안에 들면 hit(관대 — 정답 위치를 인용 목록에 포함했으면 인정).

라벨된 케이스(expected_anchor_sec is not None)만 채점 대상이다. 미라벨은 skipped(분모 제외),
답변은 났는데 anchor 0건은 errors(도출 실패)로 분리한다 — 사일런트 드롭 금지(routing/retrieval
eval 의 정직성 패턴 일관). 짝이 맞지 않으면 AnchorEvalError 로 명시적 throw 한다.
"""

from typing import Literal, TypeVar, get_args

from domain.routing import Route
from eval.schema import (
    AnchorEvalError,
    AnchorEvalResult,
    EvalCase,
    EvalRunRecord,
    PerCaseAnchor,
    RouteAnchorScore,
)

DEFAULT_ANCHOR_TOLERANCE_SEC = 5
"""케이스가 자기 anchor_tolerance_sec 를 안 가질 때 쓰는 폴백 허용오차(초).

factual anchor 는 인용된 자막 Segment 시작 시각이고 자막 한 토막이 2~5초라, "맞는 토막(±한 토막)을
인용했나"는 인정하면서 "엉뚱한 데로 점프했나"는 걸러내는 지점이 5초다. #52 파일럿(mhnZOuN1xLk
factual 17건) 실측에서 hit gap 이 0~5초에 모이고 7초 이상은 다른 토막/주제 인용이라, 5초가
한 토막 드리프트만 허용하고 오인용은 거르는 값으로 확인됐다.
"""

_HasCaseId = TypeVar("_HasCaseId", EvalCase, EvalRunRecord)

_Outcome = Literal["hit", "miss", "error", "skipped"]


def _index_by_case_id(items: list[_HasCaseId], label: str) -> dict[str, _HasCaseId]:
    """case_id 로 dict 를 만들되 중복 case_id 는 AnchorEvalError 로 거부한다(routing 패턴 차용)."""
    index: dict[str, _HasCaseId] = {}
    for item in items:
        if item.case_id in index:
            raise AnchorEvalError(f"{label}에 중복 case_id: {item.case_id}")
        index[item.case_id] = item
    return index


def _classify(case: EvalCase, record: EvalRunRecord, tol: int) -> _Outcome:
    """라벨된 케이스 한 건을 hit/miss/error 로 분류한다(skipped 는 caller 가 먼저 거른다).

    error(답변 났는데 anchor 0건) 판정이 hit 보다 먼저다 — preds 가 있으면 곧장 적중을 따진다.
    답변·anchor 둘 다 없으면(크래시·근거0 조기종료) any() 가 False 라 error 아닌 miss 로 떨어진다.
    """
    preds = record.predicted_anchor_secs
    if not preds and record.answer:
        return "error"
    assert case.expected_anchor_sec is not None  # caller 가 라벨 보장
    if any(abs(pred - case.expected_anchor_sec) <= tol for pred in preds):
        return "hit"
    return "miss"


def score_anchors(cases: list[EvalCase], records: list[EvalRunRecord]) -> AnchorEvalResult:
    """답변 anchor 정확도를 결정적으로 채점한다 — 라벨된 케이스의 hit_rate + route별 분해.

    hit_rate 분모(labeled)에는 errors 도 포함한다(도출 실패도 anchor 실패로 집계하는 정직한
    기본값). labeled==0 이면 hit_rate 는 None 으로 둬 0 나누기·가짜 0.0 을 피한다.

    Raises:
        AnchorEvalError: 빈 입력, 레코드 없는 케이스, 정답 없는 고아 레코드, 중복 case_id.
    """
    if not cases or not records:
        raise AnchorEvalError("정답지·실행결과가 모두 비어 있지 않아야 채점할 수 있음")

    case_index = _index_by_case_id(cases, "정답지")
    record_index = _index_by_case_id(records, "실행결과")

    missing = sorted(case_index.keys() - record_index.keys())
    if missing:
        raise AnchorEvalError(f"실행결과가 없는 케이스: {missing}")
    orphan = sorted(record_index.keys() - case_index.keys())
    if orphan:
        raise AnchorEvalError(f"정답지에 없는 고아 실행결과: {orphan}")

    hits = 0
    misses = 0
    errors = 0
    skipped_unlabeled = 0
    per_case: list[PerCaseAnchor] = []
    # route별 집계: expected_route 가 이 route 인 라벨된 케이스의 (labeled, hits, errors).
    per_route_labeled: dict[Route, int] = {}
    per_route_hits: dict[Route, int] = {}
    per_route_errors: dict[Route, int] = {}

    for case_id, case in case_index.items():
        record = record_index[case_id]

        if case.expected_anchor_sec is None:
            skipped_unlabeled += 1
            outcome: _Outcome = "skipped"
            tol: int | None = None
        else:
            tol = (
                case.anchor_tolerance_sec
                if case.anchor_tolerance_sec is not None
                else DEFAULT_ANCHOR_TOLERANCE_SEC
            )
            outcome = _classify(case, record, tol)
            route = case.expected_route
            per_route_labeled[route] = per_route_labeled.get(route, 0) + 1
            if outcome == "hit":
                hits += 1
                per_route_hits[route] = per_route_hits.get(route, 0) + 1
            elif outcome == "error":
                errors += 1
                per_route_errors[route] = per_route_errors.get(route, 0) + 1
            else:
                misses += 1

        per_case.append(
            PerCaseAnchor(
                case_id=case_id,
                video_id=case.video_id,
                expected_route=case.expected_route,
                expected_anchor_sec=case.expected_anchor_sec,
                predicted_anchor_secs=record.predicted_anchor_secs,
                tolerance_sec=tol,
                outcome=outcome,
            )
        )

    labeled = hits + misses + errors
    # per_route 는 등장한 route 만, get_args(Route) 순서로 결정적으로 낸다(0 나누기 회피).
    per_route = [
        RouteAnchorScore(
            route=route,
            labeled=per_route_labeled[route],
            hits=per_route_hits.get(route, 0),
            errors=per_route_errors.get(route, 0),
            hit_rate=per_route_hits.get(route, 0) / per_route_labeled[route],
        )
        for route in get_args(Route)
        if route in per_route_labeled
    ]

    return AnchorEvalResult(
        total_cases=len(case_index),
        labeled=labeled,
        skipped_unlabeled=skipped_unlabeled,
        hits=hits,
        misses=misses,
        errors=errors,
        hit_rate=hits / labeled if labeled else None,
        per_route=per_route,
        per_case=per_case,
    )

"""Routing Eval — 라우터 분류(predicted)가 사람 라벨(expected)과 얼마나 맞는지 채점.

순수 함수다(외부 의존 0). 정답지(list[EvalCase])와 실행결과(list[EvalRunRecord])를 case_id 로
짝지어 비교한다. 짝이 맞지 않으면(레코드 없는 케이스·고아 레코드·중복 case_id·빈 입력) 채점 숫자를
믿을 수 없으므로 RoutingEvalError 로 명시적 throw 한다(사일런트 실패 금지).
"""

from typing import TypeVar, get_args

from domain.routing import Route
from eval.schema import (
    EvalCase,
    EvalRunRecord,
    RouteScore,
    RoutingEvalError,
    RoutingEvalResult,
    RoutingMismatch,
)

_HasCaseId = TypeVar("_HasCaseId", EvalCase, EvalRunRecord)


def _index_by_case_id(items: list[_HasCaseId], label: str) -> dict[str, _HasCaseId]:
    """case_id 로 dict 를 만들되 중복 case_id 는 RoutingEvalError 로 거부한다."""
    index: dict[str, _HasCaseId] = {}
    for item in items:
        if item.case_id in index:
            raise RoutingEvalError(f"{label}에 중복 case_id: {item.case_id}")
        index[item.case_id] = item
    return index


def score_routing(cases: list[EvalCase], records: list[EvalRunRecord]) -> RoutingEvalResult:
    """expected_route vs predicted_route 를 채점해 전체·route별 정확도를 낸다.

    Raises:
        RoutingEvalError: 빈 입력, 레코드 없는 케이스, 정답 없는 고아 레코드, 중복 case_id.
    """
    if not cases or not records:
        raise RoutingEvalError("정답지·실행결과가 모두 비어 있지 않아야 채점할 수 있음")

    case_index = _index_by_case_id(cases, "정답지")
    record_index = _index_by_case_id(records, "실행결과")

    missing = sorted(case_index.keys() - record_index.keys())
    if missing:
        raise RoutingEvalError(f"실행결과가 없는 케이스: {missing}")
    orphan = sorted(record_index.keys() - case_index.keys())
    if orphan:
        raise RoutingEvalError(f"정답지에 없는 고아 실행결과: {orphan}")

    correct = 0
    errors = 0
    excluded_ambiguous = 0
    mismatches: list[RoutingMismatch] = []
    # route별 집계: expected_route 가 이 route 인 케이스의 (total, correct).
    per_route_total: dict[Route, int] = {}
    per_route_correct: dict[Route, int] = {}

    for case_id, case in case_index.items():
        # ambiguous 는 질문 의도가 불명이라 정답 route 를 정할 수 없다 → 채점 분모에서 제외(건수만 노출).
        # refuse-expected 는 의도가 명확하므로 답 부재와 무관하게 채점에 포함한다.
        if case.expectation == "ambiguous":
            excluded_ambiguous += 1
            continue

        expected = case.expected_route
        predicted = record_index[case_id].predicted_route

        per_route_total[expected] = per_route_total.get(expected, 0) + 1
        if predicted is None:
            errors += 1
        if predicted == expected:
            correct += 1
            per_route_correct[expected] = per_route_correct.get(expected, 0) + 1
        else:
            mismatches.append(
                RoutingMismatch(
                    case_id=case_id,
                    expected_route=expected,
                    predicted_route=predicted,
                )
            )

    total = len(case_index) - excluded_ambiguous
    # per_route 는 등장한 route 만, get_args(Route) 순서로 결정적으로 낸다(0 나누기 회피).
    per_route = [
        RouteScore(
            route=route,
            total=per_route_total[route],
            correct=per_route_correct.get(route, 0),
            accuracy=per_route_correct.get(route, 0) / per_route_total[route],
        )
        for route in get_args(Route)
        if route in per_route_total
    ]

    return RoutingEvalResult(
        total=total,
        correct=correct,
        errors=errors,
        # 전부 ambiguous(채점 대상 0건)면 0 나누기 대신 0.0 (조용한 실패·매직 회피).
        accuracy=correct / total if total else 0.0,
        per_route=per_route,
        mismatches=mismatches,
        excluded_ambiguous=excluded_ambiguous,
    )

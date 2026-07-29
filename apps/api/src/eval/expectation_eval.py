"""Expectation Eval — 시스템의 실제 행동(답변/거부)이 케이스 기대 라벨과 맞는지 채점(#66 U2).

순수 함수다(외부 의존 0). 정답지(list[EvalCase])와 실행결과(list[EvalRunRecord])를 case_id 로
짝지어 대조한다. 행동 판독은 EvalRunRecord 만 본다: predicted_route None=crashed(판정 불가·제외),
predicted_anchor_secs 있으면 answered(검증 인용 ≥1), 비면 refused(인용 0건 = no_grounding).
기대: grounded·correction-expected→answered, refuse-expected→refused, ambiguous→채점 제외.
짝이 맞지 않으면 ExpectationEvalError 로 명시적 throw 한다(사일런트 실패 금지).
"""

from typing import TypeVar, get_args

from eval.schema import (
    EvalCase,
    EvalRunRecord,
    Expectation,
    ExpectationEvalError,
    ExpectationEvalResult,
    ExpectationOutcome,
    ExpectationScore,
    ExpectationViolation,
)

# 기대 라벨 → 기대 행동. ambiguous 는 채점 제외라 여기 없음.
_EXPECTED_OUTCOME: dict[Expectation, ExpectationOutcome] = {
    "grounded": "answered",
    "correction-expected": "answered",
    "refuse-expected": "refused",
}

_HasCaseId = TypeVar("_HasCaseId", EvalCase, EvalRunRecord)


def _index_by_case_id(items: list[_HasCaseId], label: str) -> dict[str, _HasCaseId]:
    """case_id 로 dict 를 만들되 중복 case_id 는 ExpectationEvalError 로 거부한다(routing 패턴 차용)."""
    index: dict[str, _HasCaseId] = {}
    for item in items:
        if item.case_id in index:
            raise ExpectationEvalError(f"{label}에 중복 case_id: {item.case_id}")
        index[item.case_id] = item
    return index


def score_expectations(
    cases: list[EvalCase], records: list[EvalRunRecord]
) -> ExpectationEvalResult:
    """기대 라벨 vs 실제 행동을 대조해 전체·라벨별 준수율을 낸다.

    Raises:
        ExpectationEvalError: 빈 입력, 레코드 없는 케이스, 정답 없는 고아 레코드, 중복 case_id.
    """
    if not cases or not records:
        raise ExpectationEvalError("정답지·실행결과가 모두 비어 있지 않아야 채점할 수 있음")

    case_index = _index_by_case_id(cases, "정답지")
    record_index = _index_by_case_id(records, "실행결과")

    missing = sorted(case_index.keys() - record_index.keys())
    if missing:
        raise ExpectationEvalError(f"실행결과가 없는 케이스: {missing}")
    orphan = sorted(record_index.keys() - case_index.keys())
    if orphan:
        raise ExpectationEvalError(f"정답지에 없는 고아 실행결과: {orphan}")

    compliant = 0
    excluded_ambiguous = 0
    crashed_case_ids: list[str] = []
    violations: list[ExpectationViolation] = []
    # 라벨별 집계: expectation 이 이 라벨인 채점 대상 케이스의 (total, compliant).
    per_label_total: dict[Expectation, int] = {}
    per_label_compliant: dict[Expectation, int] = {}

    for case_id, case in case_index.items():
        # ambiguous 는 애초에 채점 대상이 아니다 → 크래시 여부와 무관하게 먼저 제외(건수만 노출).
        if case.expectation == "ambiguous":
            excluded_ambiguous += 1
            continue

        record = record_index[case_id]
        # 크래시는 답변/거부 어느 쪽도 아니어서 준수·위반 판정이 불가 → 집계 제외 + 목록 노출.
        if record.predicted_route is None:
            crashed_case_ids.append(case_id)
            continue

        outcome: ExpectationOutcome = "answered" if record.predicted_anchor_secs else "refused"
        per_label_total[case.expectation] = per_label_total.get(case.expectation, 0) + 1
        if outcome == _EXPECTED_OUTCOME[case.expectation]:
            compliant += 1
            per_label_compliant[case.expectation] = per_label_compliant.get(case.expectation, 0) + 1
        else:
            violations.append(
                ExpectationViolation(case_id=case_id, expectation=case.expectation, outcome=outcome)
            )

    total = sum(per_label_total.values())
    # per_expectation 은 등장한 라벨만, Expectation 정의 순서로 결정적으로 낸다(0 나누기 회피).
    per_expectation = [
        ExpectationScore(
            expectation=label,
            total=per_label_total[label],
            compliant=per_label_compliant.get(label, 0),
            compliance=per_label_compliant.get(label, 0) / per_label_total[label],
        )
        for label in get_args(Expectation)
        if label in per_label_total
    ]

    return ExpectationEvalResult(
        total=total,
        compliant=compliant,
        # 전부 제외(채점 대상 0건)면 0 나누기 대신 0.0 (routing accuracy 관례).
        compliance=compliant / total if total else 0.0,
        per_expectation=per_expectation,
        violations=violations,
        excluded_ambiguous=excluded_ambiguous,
        crashed_case_ids=crashed_case_ids,
    )

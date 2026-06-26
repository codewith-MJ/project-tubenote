"""Routing Eval 결과 → 사람이 읽는 마크다운 리포트.

순수 문자열 생성(파일 쓰기·I/O 없음). 전체 정확도(퍼센트), route별 표, 틀린 케이스 표를 낸다.
errors(실행 크래시)는 정확도와 분리해 따로 표기한다.
"""

from eval.schema import RoutingEvalResult

_PERCENT_DECIMALS = 1  # 정확도 퍼센트 소수 자릿수


def _pct(value: float) -> str:
    return f"{value * 100:.{_PERCENT_DECIMALS}f}%"


def format_routing_report(result: RoutingEvalResult) -> str:
    """RoutingEvalResult 를 마크다운 문자열로 포맷한다."""
    lines: list[str] = ["# Routing Eval 리포트", ""]

    lines.append(
        f"- 전체 정확도: **{_pct(result.accuracy)}** ({result.correct}/{result.total} 정답)"
    )
    lines.append(f"- errors (실행 크래시, 정답 불가): {result.errors}건")
    lines.append("")

    lines.append("## Route별 정확도")
    lines.append("")
    lines.append("| Route | 정확도 | 정답/전체 |")
    lines.append("|---|---|---|")
    for score in result.per_route:
        lines.append(f"| {score.route} | {_pct(score.accuracy)} | {score.correct}/{score.total} |")
    lines.append("")

    lines.append("## 틀린 케이스")
    lines.append("")
    if not result.mismatches:
        lines.append("없음")
    else:
        lines.append("| case_id | 기대 | 예측 |")
        lines.append("|---|---|---|")
        for mismatch in result.mismatches:
            predicted = mismatch.predicted_route or "(크래시)"
            lines.append(f"| {mismatch.case_id} | {mismatch.expected_route} | {predicted} |")
    lines.append("")

    return "\n".join(lines)

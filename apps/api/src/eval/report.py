"""Eval 결과 → 사람이 읽는 마크다운 리포트(routing·retrieval·anchor·expectation).

순수 문자열 생성(파일 쓰기·I/O 없음). 각 리포트는 전체 지표 + per-route/per-video 롤업 +
per-case 분해를 낸다. errors(크래시·도출 실패)는 본 지표와 분리해 표기하고, 미채점(None)·
미라벨은 placeholder(—)로 둬 깨지지 않게 한다.
"""

from typing import TypeVar

from eval.schema import (
    AnchorEvalResult,
    ExpectationEvalResult,
    PerCaseAnchor,
    PerCaseRetrieval,
    RetrievalEvalResult,
    RoutingEvalResult,
)

_PERCENT_DECIMALS = 1  # 비율 퍼센트 소수 자릿수
_SCORE_DECIMALS = 3  # 검색 지표(Recall·MRR·nDCG) 소수 자릿수
_NA = "—"  # 미채점(None)·미라벨 placeholder

_PerCase = TypeVar("_PerCase", PerCaseRetrieval, PerCaseAnchor)


def _pct(value: float) -> str:
    return f"{value * 100:.{_PERCENT_DECIMALS}f}%"


def _fmt_score(value: float | None) -> str:
    """검색 지표(0~1 점수, 퍼센트 아님) 표기. 미채점은 placeholder."""
    return _NA if value is None else f"{value:.{_SCORE_DECIMALS}f}"


def _fmt_rate(value: float | None) -> str:
    """비율(hit_rate 등, None 가능) 퍼센트 표기. 미정의는 placeholder."""
    return _NA if value is None else _pct(value)


def _mean(values: list[float]) -> float | None:
    """비-None 값들의 매크로 평균. 비면 None(가짜 0.0 금지)."""
    return sum(values) / len(values) if values else None


def _group_by_video(per_case: list[_PerCase]) -> list[tuple[str, list[_PerCase]]]:
    """per_case 를 video_id 로 그룹지어 (video_id, 케이스들) 을 video_id 정렬로 돌려준다.

    각 그룹 내부는 case_id 정렬. per-video 롤업 표(이슈 #50 수용조건)를 result 만으로 그린다.
    """
    groups: dict[str, list[_PerCase]] = {}
    for item in per_case:
        groups.setdefault(item.video_id, []).append(item)
    return [
        (video_id, sorted(items, key=lambda p: p.case_id))
        for video_id, items in sorted(groups.items())
    ]


def format_routing_report(result: RoutingEvalResult) -> str:
    """RoutingEvalResult 를 마크다운 문자열로 포맷한다."""
    lines: list[str] = ["# Routing Eval 리포트", ""]

    lines.append(
        f"- 전체 정확도(ambiguous 제외): **{_pct(result.accuracy)}** "
        f"({result.correct}/{result.total} 정답)"
    )
    lines.append(f"- errors (실행 크래시, 정답 불가): {result.errors}건")
    lines.append(f"- 채점 제외 (ambiguous, 의도 불명): {result.excluded_ambiguous}건")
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


def format_retrieval_report(result: RetrievalEvalResult) -> str:
    """RetrievalEvalResult 를 마크다운 문자열로 포맷한다(헤드라인 + per-video 롤업 + per-case).

    coverage/exact/MRR/nDCG 는 0~1 점수라 퍼센트가 아닌 소수 3자리로 낸다. use·K 를 헤더에
    드러내 어느 순위 리스트를 어떤 절단으로 봤는지 명시한다.
    """
    lines: list[str] = [f"# Retrieval Eval 리포트 ({result.use} 뷰, K={result.k})", ""]

    lines.append(
        f"- 채점 케이스: {result.total_cases}건 (미라벨 skipped: {result.skipped_unlabeled}건)"
    )
    cov, exact, mrr, ndcg = (
        result.coverage_recall,
        result.exact_recall,
        result.mrr,
        result.ndcg,
    )
    lines.append(f"- coverage Recall@K: **{_fmt_score(cov.mean)}** (scored {cov.scored_cases}건)")
    lines.append(f"- exact_recall@K: {_fmt_score(exact.mean)} (scored {exact.scored_cases}건)")
    lines.append(f"- MRR: {_fmt_score(mrr.mean)} (scored {mrr.scored_cases}건)")
    lines.append(f"- nDCG@K: {_fmt_score(ndcg.mean)} (scored {ndcg.scored_cases}건)")
    lines.append("")

    lines.append("## Video별 (롤업)")
    lines.append("")
    lines.append("| video_id | coverage_recall | exact_recall | MRR | nDCG | scored |")
    lines.append("|---|---|---|---|---|---|")
    for video_id, group in _group_by_video(result.per_case):
        v_cov = _mean([p.coverage_recall for p in group if p.coverage_recall is not None])
        v_exact = _mean([p.exact_recall for p in group if p.exact_recall is not None])
        v_mrr = _mean([p.mrr for p in group if p.mrr is not None])
        v_ndcg = _mean([p.ndcg for p in group if p.ndcg is not None])
        scored = sum(1 for p in group if p.coverage_recall is not None)
        lines.append(
            f"| {video_id} | {_fmt_score(v_cov)} | {_fmt_score(v_exact)} | "
            f"{_fmt_score(v_mrr)} | {_fmt_score(v_ndcg)} | {scored} |"
        )
    lines.append("")

    lines.append("## 케이스별 (video_id · case_id)")
    lines.append("")
    lines.append("| video_id | case_id | coverage_recall | exact_recall | MRR | nDCG |")
    lines.append("|---|---|---|---|---|---|")
    for p in sorted(result.per_case, key=lambda c: (c.video_id, c.case_id)):
        lines.append(
            f"| {p.video_id} | {p.case_id} | {_fmt_score(p.coverage_recall)} | "
            f"{_fmt_score(p.exact_recall)} | {_fmt_score(p.mrr)} | {_fmt_score(p.ndcg)} |"
        )
    lines.append("")

    return "\n".join(lines)


def format_anchor_report(result: AnchorEvalResult) -> str:
    """AnchorEvalResult 를 마크다운 문자열로 포맷한다(적중률 + per-route/per-video + per-case).

    errors(답변은 났는데 anchor 도출 0건)는 적중률과 분리 표기한다. 미라벨 케이스는 기대 anchor
    를 (미라벨)로, 도출 0건은 예측 anchors 를 placeholder 로 둔다.
    """
    lines: list[str] = ["# Anchor Eval 리포트", ""]

    lines.append(
        f"- 적중률(hit_rate): **{_fmt_rate(result.hit_rate)}** "
        f"(hits {result.hits} / labeled {result.labeled})"
    )
    lines.append(f"- errors (답변은 났는데 anchor 도출 0건): {result.errors}건")
    lines.append(f"- 미라벨 skipped: {result.skipped_unlabeled}건")
    lines.append("")

    lines.append("## Route별 적중")
    lines.append("")
    if not result.per_route:
        lines.append("없음")
    else:
        lines.append("| Route | 적중률 | hits/labeled | errors |")
        lines.append("|---|---|---|---|")
        for score in result.per_route:
            lines.append(
                f"| {score.route} | {_fmt_rate(score.hit_rate)} | "
                f"{score.hits}/{score.labeled} | {score.errors} |"
            )
    lines.append("")

    lines.append("## Video별 적중")
    lines.append("")
    lines.append("| video_id | 적중률 | hits/labeled |")
    lines.append("|---|---|---|")
    for video_id, group in _group_by_video(result.per_case):
        labeled = sum(1 for p in group if p.outcome != "skipped")
        hits = sum(1 for p in group if p.outcome == "hit")
        rate = hits / labeled if labeled else None
        lines.append(f"| {video_id} | {_fmt_rate(rate)} | {hits}/{labeled} |")
    lines.append("")

    lines.append("## 케이스별 (video_id · case_id)")
    lines.append("")
    lines.append("| video_id | case_id | route | 기대 anchor | 예측 anchors | tol | 판정 |")
    lines.append("|---|---|---|---|---|---|---|")
    for p in sorted(result.per_case, key=lambda c: (c.video_id, c.case_id)):
        expected = "(미라벨)" if p.expected_anchor_sec is None else str(p.expected_anchor_sec)
        predicted = ", ".join(str(sec) for sec in p.predicted_anchor_secs) or _NA
        tol = _NA if p.tolerance_sec is None else str(p.tolerance_sec)
        lines.append(
            f"| {p.video_id} | {p.case_id} | {p.expected_route} | {expected} | "
            f"{predicted} | {tol} | {p.outcome} |"
        )
    lines.append("")

    return "\n".join(lines)


def format_expectation_report(result: ExpectationEvalResult) -> str:
    """ExpectationEvalResult 를 마크다운 문자열로 포맷한다(준수율 + 라벨별 + 위반 케이스).

    ambiguous(채점 대상 아님)·crashed(판정 불가)는 준수율과 분리 표기한다 — 크래시는 건수만이
    아니라 case_id 목록으로 노출해 어느 케이스가 빠졌는지 보이게 한다.
    """
    lines: list[str] = ["# Expectation Eval 리포트", ""]

    lines.append(
        f"- 기대 준수율(ambiguous·크래시 제외): **{_pct(result.compliance)}** "
        f"({result.compliant}/{result.total} 준수)"
    )
    lines.append(f"- 채점 제외 (ambiguous, 채점 대상 아님): {result.excluded_ambiguous}건")
    crashed = ", ".join(result.crashed_case_ids) or "없음"
    lines.append(
        f"- 집계 제외 (실행 크래시, 판정 불가): {len(result.crashed_case_ids)}건 — {crashed}"
    )
    lines.append("")

    lines.append("## 기대 라벨별 준수율")
    lines.append("")
    if not result.per_expectation:
        lines.append("없음")
    else:
        lines.append("| expectation | 준수율 | 준수/전체 |")
        lines.append("|---|---|---|")
        for score in result.per_expectation:
            lines.append(
                f"| {score.expectation} | {_pct(score.compliance)} | "
                f"{score.compliant}/{score.total} |"
            )
    lines.append("")

    lines.append("## 위반 케이스")
    lines.append("")
    if not result.violations:
        lines.append("없음")
    else:
        lines.append("| case_id | 기대 | 실제 행동 |")
        lines.append("|---|---|---|")
        for violation in result.violations:
            lines.append(f"| {violation.case_id} | {violation.expectation} | {violation.outcome} |")
    lines.append("")

    return "\n".join(lines)

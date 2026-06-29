"""Retrieval Eval — 검색이 정답(시간 구간)을 상위권에 끌어올렸는지 결정적으로 채점.

LLM 없이(순수 함수, 외부 의존 0) 정답지(list[EvalCase])와 실행결과(list[EvalRunRecord])를
case_id 로 짝지어 검색 지표 4종을 낸다: coverage Recall@K · exact_recall@K · MRR · nDCG.

이 파일의 아래 술어 3종이 모든 지표의 밑바탕이다 — "이 청크가 이 정답을 덮나?"를 판정한다.
정답 1차 진실은 시간 구간(ExpectedSpan)이라 청크 크기 Ablation 재인덱싱(chunk_id 변동)에도
시간겹침으로 정답 판정이 살아남는다(#50 설계 핵심). retrieval 매칭의 시간겹침은 tol=0 고정
(expected_span 경계 자체가 진실). anchor_tolerance_sec 는 U3(score_anchors) 전용이라 여기 안 쓴다.
"""

import math
from typing import Literal, TypeVar

from eval.schema import (
    EvalCase,
    EvalRunRecord,
    ExpectedSpan,
    PerCaseRetrieval,
    RetrievalEvalError,
    RetrievalEvalResult,
    RetrievalMetricSummary,
    RetrievedSpan,
)

_HasCaseId = TypeVar("_HasCaseId", EvalCase, EvalRunRecord)


def _overlaps(c_start: int, c_end: int, span: ExpectedSpan, tol: int = 0) -> bool:
    """청크 구간 [c_start, c_end] 와 정답 구간 [span.start, span.end] 가 겹치는가 (경계 포함).

    두 닫힌 구간이 겹칠 조건은 "한쪽 시작이 다른 쪽 끝보다 뒤가 아님"의 양방향이다. tol 은
    경계를 양쪽으로 넓히는 여유(retrieval 에선 0 으로만 쓴다).
    """
    return c_start <= span.end_sec + tol and span.start_sec - tol <= c_end


def _covered_spans(chunk: RetrievedSpan, spans: list[ExpectedSpan], tol: int) -> set[int]:
    """이 청크가 덮는 정답 구간들의 인덱스 집합.

    sparse-only 청크(start/end 가 None)는 시간 정보가 없어 시간매칭이 불가능하므로 빈 집합을
    돌려준다(정확일치만 인정되는 건 _is_relevant 가 처리). coverage 계열 지표(Recall·nDCG)는
    이 함수만 쓴다(시간 기준, config 불변).
    """
    if chunk.start_sec is None or chunk.end_sec is None:
        return set()
    return {
        i for i, span in enumerate(spans) if _overlaps(chunk.start_sec, chunk.end_sec, span, tol)
    }


def _is_relevant(chunk: RetrievedSpan, case: EvalCase, tol: int) -> bool:
    """청크가 정답인가 — chunk_id 정확일치 OR 정답 구간 시간겹침(이중 키). MRR 이 쓴다.

    둘 중 하나라도 맞으면 relevant. expected_chunk_ids 와 expected_spans 가 둘 다 있으면
    id 매칭도 첫 relevant 순위 탐색에 기여한다.
    """
    return chunk.chunk_id in case.expected_chunk_ids or bool(
        _covered_spans(chunk, case.expected_spans, tol)
    )


# --- 케이스(질문) 한 건의 지표 4종 (위 술어 위에 얹는 2층) ---
# 모든 함수는 분모가 비지 않음을 caller(score_retrieval)가 게이트한다고 가정한다
# (spans 또는 expected_chunk_ids 가 있을 때만 호출). retrieval 시간겹침은 tol=0 고정.


def _coverage_recall(chunks: list[RetrievedSpan], spans: list[ExpectedSpan], k: int) -> float:
    """coverage Recall@K — 정답 구간 중 top-K 청크가 *하나라도 덮은* 비율 (헤드라인).

    순위는 보지 않는다(top-K 안에 있기만 하면 인정). 분모가 정답 구간 수라 config 불변.
    검색 0건이면 covered 빈 집합 → 0.0(에러 아님). caller 가 spans 비었으면 호출하지 않는다.
    """
    topk = chunks[:k]
    covered: set[int] = set()
    for chunk in topk:
        covered |= _covered_spans(chunk, spans, tol=0)
    return len(covered) / len(spans)


def _exact_recall(chunks: list[RetrievedSpan], expected_chunk_ids: list[str], k: int) -> float:
    """exact_recall@K — expected_chunk_ids 중 top-K 에 chunk_id 가 정확히 든 비율 (baseline 보조).

    시간이 아니라 chunk_id 글자 일치. 재인덱싱하면 0 으로 떨어지는 게 정상이라 헤드라인 아님.
    caller 가 expected_chunk_ids 비었으면 호출하지 않는다.
    """
    topk_ids = {chunk.chunk_id for chunk in chunks[:k]}
    hit = topk_ids & set(expected_chunk_ids)
    return len(hit) / len(expected_chunk_ids)


def _mrr(chunks: list[RetrievedSpan], case: EvalCase) -> float:
    """MRR — 첫 relevant 청크 순위 r 의 역수 1/r. K 를 받지 않고 반환된 전체 리스트에서 찾는다.

    relevant 판정은 이중 키(_is_relevant: chunk_id OR span 겹침). 첫 relevant 가 1위면 1.0,
    2위면 0.5, 없으면 0.0. caller 가 spans 있을 때만 호출한다(config 불변 헤드라인 유지).
    """
    rank = next(
        (i for i, chunk in enumerate(chunks, start=1) if _is_relevant(chunk, case, tol=0)), None
    )
    return 1.0 / rank if rank is not None else 0.0


def _ndcg(chunks: list[RetrievedSpan], spans: list[ExpectedSpan], k: int) -> float:
    """nDCG@K (span-coverage 버전) — 각 정답 구간이 *처음 덮인 순위*에 보상, 위일수록 높음.

    IDCG 가 (정답 수 S, K)에만 의존해 재인덱싱에도 견고하다(표준 binary nDCG 는 검색된 relevant
    청크 수에 묶여 config 종속). DCG 는 **서로 다른 순위만**(set) 합산한다 — 한 청크가 정답 구간
    2개를 동시에 덮으면 같은 순위가 두 번 더해져 nDCG>1 이 나는 버그를 막는다(dedupe 핵심).
    """
    span_count = len(spans)
    first_rank: dict[int, int] = {}  # 정답 구간 인덱스 → 처음 덮인 1-based 순위
    for rank, chunk in enumerate(chunks[:k], start=1):
        for span_idx in _covered_spans(chunk, spans, tol=0):
            first_rank.setdefault(span_idx, rank)
    credited = sorted(set(first_rank.values()))  # 순위 단위 dedupe → DCG ≤ IDCG 보장
    dcg = sum(1.0 / math.log2(rank + 1) for rank in credited)
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, min(span_count, k) + 1))
    return dcg / idcg if idcg > 0 else 0.0


# --- 조립 본체: 케이스 N개를 짝지어 채점하고 매크로 평균으로 묶는다 (위 부품 위에 얹는 3층) ---


def _index_by_case_id(items: list[_HasCaseId], label: str) -> dict[str, _HasCaseId]:
    """case_id 로 dict 를 만들되 중복 case_id 는 RetrievalEvalError 로 거부한다(routing 패턴 차용)."""
    index: dict[str, _HasCaseId] = {}
    for item in items:
        if item.case_id in index:
            raise RetrievalEvalError(f"{label}에 중복 case_id: {item.case_id}")
        index[item.case_id] = item
    return index


def _summarize(values: list[float]) -> RetrievalMetricSummary:
    """지표 한 종의 케이스별 값 리스트 → 매크로 평균 + scorable 분모. 값 0건이면 mean=None."""
    if not values:
        return RetrievalMetricSummary(scored_cases=0, mean=None)
    return RetrievalMetricSummary(scored_cases=len(values), mean=sum(values) / len(values))


def score_retrieval(
    cases: list[EvalCase],
    records: list[EvalRunRecord],
    *,
    k: int,
    use: Literal["retrieved", "reranked"],
) -> RetrievalEvalResult:
    """검색 품질을 결정적으로 채점한다 — 케이스별 지표 4종을 매크로 평균으로 묶는다.

    use 로 어느 순위 리스트(retrieved/reranked)를 채점할지 고른다. 케이스별 scorability:
    expected_spans 있으면 coverage_recall·mrr·ndcg, expected_chunk_ids 있으면 exact_recall,
    둘 다 없으면 skipped_unlabeled. 지표마다 채점 가능한 케이스가 달라 분모를 따로 집계한다.

    빈 view(reranked 우회 등)는 검색 0건으로 보고 0.0 으로 채점한다(skip 아님) — overview 를
    reranked 뷰에서 빼는 필터링은 caller(리포트) 책임이다.

    Raises:
        RetrievalEvalError: 빈 입력, 레코드 없는 케이스, 정답 없는 고아 레코드, 중복 case_id.
    """
    if not cases or not records:
        raise RetrievalEvalError("정답지·실행결과가 모두 비어 있지 않아야 채점할 수 있음")

    case_index = _index_by_case_id(cases, "정답지")
    record_index = _index_by_case_id(records, "실행결과")

    missing = sorted(case_index.keys() - record_index.keys())
    if missing:
        raise RetrievalEvalError(f"실행결과가 없는 케이스: {missing}")
    orphan = sorted(record_index.keys() - case_index.keys())
    if orphan:
        raise RetrievalEvalError(f"정답지에 없는 고아 실행결과: {orphan}")

    recall_values: list[float] = []
    exact_values: list[float] = []
    mrr_values: list[float] = []
    ndcg_values: list[float] = []
    skipped_unlabeled = 0
    per_case: list[PerCaseRetrieval] = []

    for case_id, case in case_index.items():
        record = record_index[case_id]
        chunks = record.reranked_spans if use == "reranked" else record.retrieved_spans

        recall_value: float | None = None
        exact_value: float | None = None
        mrr_value: float | None = None
        ndcg_value: float | None = None

        if case.expected_spans:
            recall_value = _coverage_recall(chunks, case.expected_spans, k)
            ndcg_value = _ndcg(chunks, case.expected_spans, k)
            mrr_value = _mrr(chunks, case)
            recall_values.append(recall_value)
            ndcg_values.append(ndcg_value)
            mrr_values.append(mrr_value)
        if case.expected_chunk_ids:
            exact_value = _exact_recall(chunks, case.expected_chunk_ids, k)
            exact_values.append(exact_value)
        if not case.expected_spans and not case.expected_chunk_ids:
            skipped_unlabeled += 1

        per_case.append(
            PerCaseRetrieval(
                case_id=case_id,
                video_id=case.video_id,
                coverage_recall=recall_value,
                exact_recall=exact_value,
                mrr=mrr_value,
                ndcg=ndcg_value,
            )
        )

    return RetrievalEvalResult(
        k=k,
        use=use,
        total_cases=len(case_index),
        skipped_unlabeled=skipped_unlabeled,
        coverage_recall=_summarize(recall_values),
        exact_recall=_summarize(exact_values),
        mrr=_summarize(mrr_values),
        ndcg=_summarize(ndcg_values),
        per_case=per_case,
    )

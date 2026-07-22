"""평가 실행층 — EvalCase 를 그래프로 돌려 EvalRunRecord 로 받아 적는다(#48 U3).

흐름: U1 정답지 → [run_eval] 결과표 → U2 score_routing 채점 → 리포트.
#48 은 라우팅까지만 실행한다(라우터 전용 그래프를 받음). 검색·답변 칸은 기본값으로 두고
#50·#51 메트릭이 전체 그래프를 끼워 같은 run_eval 로 채울 자리다.

run_eval 은 그래프를 불투명 경계로만 쓴다(invoke 후 state 를 .get 으로 읽음) — eval 이
application 내부(classify_route)를 끌어다 쓰지 않게 하는 레이어링 선택.
"""

import logging
from dataclasses import asdict
from typing import cast

from langchain_core.tracers.context import collect_runs
from langchain_core.tracers.run_collector import RunCollectorCallbackHandler
from langgraph.graph.state import CompiledStateGraph

from application.ask_service import validate_for_route
from application.retrieve_service import RetrievedChunk
from domain.routing import Route
from eval.schema import EvalCase, EvalRunRecord, RetrievedSpan
from graph.state import AgentState

logger = logging.getLogger(__name__)

# AgentState 입력 계약상 필수지만 라우팅은 query 만 본다. 그래프-불문 유지 위해 전체 그래프가
# 요구하는 user_id·video_id 도 함께 넘긴다(라우터-only 그래프는 무시).
EVAL_USER_ID = "eval"


def run_eval(graph: CompiledStateGraph[AgentState], cases: list[EvalCase]) -> list[EvalRunRecord]:
    """각 EvalCase 를 그래프로 실행해 EvalRunRecord 리스트를 만든다.

    케이스별 예외는 잡아 predicted_route=None 으로 기록하고 다음 케이스로 진행한다(한 건의
    일시 실패가 나머지 측정을 버리지 않게). 입력과 같은 길이·순서로 반환한다.
    """
    return [_run_case(graph, case) for case in cases]


def _run_case(graph: CompiledStateGraph[AgentState], case: EvalCase) -> EvalRunRecord:
    """케이스 1건을 invoke 한다. 예외는 잡아 크래시 레코드(predicted_route=None)로 남긴다.

    넓은 except 를 쓰는 이유: 평가 배치 경계라 외부 의존(LLM 등) 실패를 로그+레코드로 드러내고
    한 건이 전체를 중단시키지 않게 한다 — 조용한 삼킴이 아니다. BaseException 은 잡지 않아
    KeyboardInterrupt(Ctrl-C)·SystemExit 는 그대로 전파된다.
    """
    try:
        with collect_runs() as cb:
            state = graph.invoke(
                {
                    "query": case.question,
                    "user_id": EVAL_USER_ID,
                    "video_id": case.video_id,
                },
                config={"configurable": {"emit": None}},
            )
    except Exception:
        logger.exception("평가 케이스 실행 실패 case_id=%s", case.case_id)
        return EvalRunRecord(case_id=case.case_id)
    # invoke 는 AgentState 형태를 돌려주지만 langgraph 타입은 dict[str, Any] 로 느슨하다.
    return _record_from_state(case.case_id, cast(AgentState, state), _pick_run_id(cb))


def _record_from_state(case_id: str, state: AgentState, run_id: str | None) -> EvalRunRecord:
    """그래프 최종 state 를 EvalRunRecord 로 매핑한다.

    라우터 전용 그래프에선 검색·답변 키가 없어 .get 이 기본값으로 떨어진다(#48 은 route 만 채점).
    full ask_graph 에선 검색 청크의 시간 정보(retrieved/reranked_spans)와 답변 인용의 anchor 시각
    (predicted_anchor_secs)을 추가로 적어 #50 결정적 메트릭이 소비한다.
    citations 의 RawCitation 은 frozen dataclass 라 asdict 로 {chunk_id, quote} 직렬화한다.
    """
    retrieved = state.get("retrieved_chunks", [])
    reranked = state.get("reranked_chunks", [])
    # #62: route 는 실제 답 만든 경로(fallback 시 factual). 채점 predicted_route 는 라우터 원 분류
    # 우선(original_route)이라야 정직하다 — fallback 이 라우터 실수를 덮은 걸 라우터 성적으로 안 친다.
    # original_route 는 None(미발동) 또는 non-empty Route 라 `or` 안전(ask_service 판독 관례와 동일).
    answer_route = state.get("route")
    predicted_route = state.get("original_route") or answer_route
    return EvalRunRecord(
        case_id=case_id,
        predicted_route=predicted_route,
        answer_route=answer_route,
        fallback_used=state.get("fallback_used", False),
        retrieved_chunk_ids=[c.chunk_id for c in retrieved],
        reranked_chunk_ids=[c.chunk_id for c in reranked],
        retrieved_spans=[_to_span(c) for c in retrieved],
        reranked_spans=[_to_span(c) for c in reranked],
        answer=state.get("draft_answer"),
        citations=[asdict(c) for c in state.get("citations", [])],
        # anchor 는 실제 답 만든 경로·청크 기준이라야 정합 → answer_route 전달.
        predicted_anchor_secs=_derive_anchor_secs(state, answer_route),
        langsmith_run_id=run_id,
    )


def _to_span(chunk: RetrievedChunk) -> RetrievedSpan:
    """RetrievedChunk 의 시간 정보만 RetrievedSpan 으로 옮긴다.

    sparse-only chunk 는 start/end 가 None(D-002 일관) 이므로 그대로 None 을 보존한다 —
    시간겹침 매칭 불가를 사일런트로 위장하지 않는다.
    """
    return RetrievedSpan(chunk_id=chunk.chunk_id, start_sec=chunk.start_sec, end_sec=chunk.end_sec)


def _derive_anchor_secs(state: AgentState, route: Route | None) -> list[int]:
    """답변 인용의 anchor 시각을 도출한다(그래프 사후 후처리).

    #62: full ask 그래프는 validate 노드가 이미 검증·anchor 도출을 마쳐 validated_citations 를
    state 에 남긴다(reranked→retrieved 폴백 청크 선택도 여기와 동일 — 재계산과 비트 단위로 같음).
    키가 있으면 그대로 써서 이중 검증을 피한다(fallback 후 route·chunks 정합도 자동 보장).

    키가 없으면(라우터 전용 그래프·손제작 state) 기존 경로: ask_service.ask 와 동일하게
    reranked(있으면)/retrieved 청크 전체를 validate_for_route 에 넘겨 운영과 같은 anchor 를 얻는다.
    route 미상·인용 0건이면 도출 대상이 없어 빈 리스트를 돌려준다.
    """
    if "validated_citations" in state:
        return [c.anchor_sec for c in state["validated_citations"]]
    if route is None:
        return []
    chunks = state.get("reranked_chunks")
    if chunks is None:
        chunks = state.get("retrieved_chunks", [])
    raw_citations = state.get("citations", [])
    if not raw_citations:
        return []
    return [c.anchor_sec for c in validate_for_route(route, raw_citations, chunks)]


def _pick_run_id(cb: RunCollectorCallbackHandler) -> str | None:
    """collect_runs 가 모은 run 중 top-level(부모 없는) run id 를 best-effort 로 돌려준다.

    트레이싱이 꺼져 있어도 LangGraph 실행 run 은 in-memory 로 잡힌다(없으면 None). 실제 트레이스
    링크 가치는 라이브 트레이싱이 도는 U4 에서 실현된다.
    """
    runs = cb.traced_runs
    if not runs:
        return None
    root = next((r for r in runs if r.parent_run_id is None), runs[-1])
    return str(root.id)

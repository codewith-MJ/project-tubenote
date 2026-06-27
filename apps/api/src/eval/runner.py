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

from eval.schema import EvalCase, EvalRunRecord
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
    citations 의 RawCitation 은 frozen dataclass 라 asdict 로 {chunk_id, quote} 직렬화한다.
    """
    return EvalRunRecord(
        case_id=case_id,
        predicted_route=state.get("route"),
        retrieved_chunk_ids=[c.chunk_id for c in state.get("retrieved_chunks", [])],
        reranked_chunk_ids=[c.chunk_id for c in state.get("reranked_chunks", [])],
        answer=state.get("draft_answer"),
        citations=[asdict(c) for c in state.get("citations", [])],
        langsmith_run_id=run_id,
    )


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

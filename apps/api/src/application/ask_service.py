"""AskService — Ask 그래프를 감싸는 유즈케이스 (검색 게이트·Citation 검증·no_grounding 정책).

graph(U5)는 부품 호출만 하고 정책 판단은 남겨 둔다(graph/state.py 주석). 이 서비스가 그래프를
실행한 뒤 ① 검색 게이트(인용 가능한 근거 0건이면 토큰 흘리기 전 차단 — 게이트 자체는 그래프
조건부 엣지가 수행, 여기선 그 결과를 no_grounding 으로 결론)② LLM 날것 citation 검증·anchor
서버 도출(domain.citation) ③ 유효 citation 0건이면 no_grounding 을 판정한다.

스트리밍은 호출자가 넘긴 emit 콜백으로 흘리고(answer_node 가 config 로 받아 호출), 종료 시
결과 객체를 반환한다. 동기→비동기(SSE) 변환·delta 프레이밍은 transport(api/U7)가 담당한다.

no_grounding 두 경우(게이트 차단 = 델타 전 / 사후 citation 0 = 델타 후)는 동일한 AskNoGrounding
으로 귀결된다. 차이는 그 앞에 델타가 흘렀는지뿐이고, 그것은 emit 호출 여부로 자연히 드러난다.

외부 의존(LLM·retrieve) 자체의 실패는 graph.invoke 가 throw 하며, 여기서 잡지 않고 전파한다
(catch-all 금지 — 사일런트 실패 방지, api 레이어가 HTTP/error 로 매핑).
"""

import time
from collections.abc import Callable
from dataclasses import dataclass

from langgraph.graph.state import CompiledStateGraph

from domain.citation import Citation, CitationCandidate, validate_citations
from domain.routing import Route
from graph.state import AgentState


@dataclass(frozen=True)
class AskSuccess:
    """근거 있는 답변 완료. citations 의 anchor_sec 은 서버 도출(매칭 Segment.start_sec)."""

    route: Route
    citations: list[Citation]
    latency_ms: int


@dataclass(frozen=True)
class AskNoGrounding:
    """근거 부족으로 답을 확정하지 못함. 사용자 재시도 안내용(retryable)."""

    retryable: bool = True
    error_code: str = "no_grounding"


AskResult = AskSuccess | AskNoGrounding


def ask(
    graph: CompiledStateGraph[AgentState],
    user_id: str,
    video_id: str,
    query: str,
    *,
    emit: Callable[[str], None] | None = None,
) -> AskResult:
    """그래프를 실행하고 citation 을 검증해 답변 결과(성공 / no_grounding)를 돌려준다."""
    start = time.monotonic()
    state = graph.invoke(
        {"query": query, "user_id": user_id, "video_id": video_id},
        config={"configurable": {"emit": emit}},
    )
    candidates = [
        CitationCandidate(chunk_id=chunk.chunk_id, segments=chunk.segments)
        for chunk in state.get("reranked_chunks", [])
        if chunk.segments is not None
    ]
    validated = validate_citations(state.get("citations", []), candidates)
    latency_ms = int((time.monotonic() - start) * 1000)

    if not validated:
        return AskNoGrounding()
    return AskSuccess(route=state["route"], citations=validated, latency_ms=latency_ms)

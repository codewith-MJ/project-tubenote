"""Ask 그래프 컴파일: START → Router → Retrieve → [게이트] → (Rerank) → Answer → Validate → [게이트] → END.

노드 간 직접 호출 없이 엣지로만 전이한다(CLAUDE §3.2). 어댑터는 빌드 시 노드에 바인딩하고,
요청별 emit 콜백은 invoke 시 config["configurable"]["emit"] 로 주입한다(graph/nodes 참조).
factual·overview 답변 모두 Answer 는 델타를 흘리지 않고 Validate 가 검증 통과 후 통짜로
방출한다(#62 U5 전면 버퍼링 — 검증 실패한 거부 초안 비노출, fallback 후 2차 factual 번복 제거).
Retrieve 직후 검색 게이트(grounding_gate)가 인용 가능한 근거가 없으면 곧장 END 로 보내
Answer 가 토큰을 흘리기 전에 끊는다. 게이트는 route-aware 3-way: factual 은 Rerank 를 거쳐
Answer, overview 는 Rerank 를 우회해 곧장 Answer 로 간다. Rerank 는 Reranker 포트로 query
관련도 상위 RERANK_TOP_K 를 추려 Answer 로 넘긴다.
Validate 뒤 검증 게이트(validation_gate)는 검증된 인용이 있으면 END, overview 가 0건이면
Fallback 노드로 보내 route 를 factual 로 교정하고 Retrieve 부터 재진입시킨다(#62 U3 — 오분류로
인한 거짓 거부 방지). fallback_used 래치로 재진입은 1회, overview→factual 단방향만.
"""

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from graph.nodes import (
    grounding_gate,
    make_answer_node,
    make_fallback_node,
    make_rerank_node,
    make_retrieve_node,
    make_router_node,
    make_validate_node,
    validation_gate,
)
from graph.state import AgentState
from ports.embedder import Embedder
from ports.llm_client import LLMClient
from ports.reranker import Reranker
from ports.sparse_index import SparseIndex
from ports.vector_store import VectorStore


def build_ask_graph(
    *,
    embedder: Embedder,
    vector_store: VectorStore,
    sparse_index: SparseIndex,
    llm: LLMClient,
    reranker: Reranker,
    answer_temperature: float | None = None,
) -> CompiledStateGraph[AgentState]:
    """Ask 그래프를 컴파일한다. 노드는 부품에 바인딩, emit 은 invoke config 로 주입.

    answer_temperature 는 answer 노드에만 적용(#66 U6 실험 배선). None 이면 제공자 기본값,
    라우터의 temperature=0 과는 무관하다."""
    graph: StateGraph[AgentState] = StateGraph(AgentState)
    graph.add_node("router", make_router_node(llm))
    graph.add_node("retrieve", make_retrieve_node(embedder, vector_store, sparse_index))
    graph.add_node("rerank", make_rerank_node(reranker))
    graph.add_node("answer", make_answer_node(llm, temperature=answer_temperature))
    graph.add_node("validate", make_validate_node())
    graph.add_node("fallback", make_fallback_node())

    graph.add_edge(START, "router")
    graph.add_edge("router", "retrieve")
    # 검색 게이트(route-aware): 근거 없으면 END / factual → rerank / overview → answer(rerank 우회).
    graph.add_conditional_edges(
        "retrieve", grounding_gate, {"rerank": "rerank", "answer": "answer", END: END}
    )
    graph.add_edge("rerank", "answer")
    graph.add_edge("answer", "validate")
    # 검증 게이트: 검증된 인용이 있으면 END / overview 가 0건이면 fallback 으로 factual 재검색(#62 U3).
    graph.add_conditional_edges("validate", validation_gate, {"fallback": "fallback", END: END})
    graph.add_edge("fallback", "retrieve")

    return graph.compile()


def build_routing_graph(llm: LLMClient) -> CompiledStateGraph[AgentState]:
    """라우팅 평가용 — router 노드만 도는 그래프(START → router → END).

    #48 Routing Eval 은 길 선택만 채점하므로 검색·리랭킹·답변을 돌리지 않는다(라우팅 정확도와
    무관·실행 준비물 최소화). run_eval 은 이 그래프를 받아 invoke 하고 state["route"] 만 읽는다.
    """
    graph: StateGraph[AgentState] = StateGraph(AgentState)
    graph.add_node("router", make_router_node(llm))
    graph.add_edge(START, "router")
    graph.add_edge("router", END)

    return graph.compile()

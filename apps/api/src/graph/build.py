"""Ask 그래프 컴파일: START → Router → Retrieve → Rerank → Answer → END (factual).

노드 간 직접 호출 없이 엣지로만 전이한다(CLAUDE §3.2). 어댑터는 빌드 시 노드에 바인딩하고,
요청별 emit 콜백은 invoke 시 config["configurable"]["emit"] 로 주입한다(graph/nodes 참조).
Rerank 는 no-op 통과 자리이며, overview 분기·재정렬 실통합은 #8/#9.
"""

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from graph.nodes import make_answer_node, make_retrieve_node, rerank_node, router_node
from graph.state import AgentState
from ports.embedder import Embedder
from ports.llm_client import LLMClient
from ports.sparse_index import SparseIndex
from ports.vector_store import VectorStore


def build_ask_graph(
    *,
    embedder: Embedder,
    vector_store: VectorStore,
    sparse_index: SparseIndex,
    llm: LLMClient,
) -> CompiledStateGraph[AgentState]:
    """factual Route 그래프를 컴파일한다. 노드는 부품에 바인딩, emit 은 invoke config 로 주입."""
    graph: StateGraph[AgentState] = StateGraph(AgentState)
    graph.add_node("router", router_node)
    graph.add_node("retrieve", make_retrieve_node(embedder, vector_store, sparse_index))
    graph.add_node("rerank", rerank_node)
    graph.add_node("answer", make_answer_node(llm))

    graph.add_edge(START, "router")
    graph.add_edge("router", "retrieve")
    graph.add_edge("retrieve", "rerank")
    graph.add_edge("rerank", "answer")
    graph.add_edge("answer", END)

    return graph.compile()

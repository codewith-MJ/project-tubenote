"""Ask 그래프 노드 (factual Route). application/domain 부품 호출의 얇은 wrapper.

노드는 부품만 호출하고 정책 판단은 하지 않는다(CLAUDE §3.2). 어댑터(embedder/vector_store/
sparse_index/llm)는 빌드 시 노드에 바인딩(make_* 팩토리)하고, 요청별 emit 콜백은 invoke 시
config["configurable"]["emit"] 로 받는다(요청마다 다른 런타임 값이라 빌드 시 못 박음).

answer_node 설계 요지:
- LLM 출력 schema 의 citation 은 {chunk_id, quote} 만 — anchor_sec 는 서버(domain.citation)가
  도출하므로 LLM 에 초를 내게 하지 않는다.
- 시간/점프의 단일 진실은 citation(서버 도출 anchor)이다. LLM 이 답변 본문에 인라인 [mm:ss] 를
  쓰면 그 값이 실제 근거 위치와 어긋날 수 있어(D-006), 본문에는 타임스탬프를 쓰지 않게 한다.
- sparse-only(text/segments=None, D-002) chunk 는 인용 불가라 컨텍스트에서 제외하며, 상위
  ANSWER_CONTEXT_TOP_N 개의 payload 보유분만 컨텍스트로 쓴다.
- citation 검증·anchor 도출·no_grounding 판단은 여기서 하지 않는다(application/AskService 책임).
"""

from collections.abc import Callable
from typing import TYPE_CHECKING

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END
from pydantic import BaseModel

from application.retrieve_service import RetrievedChunk, hybrid_retrieve
from domain.citation import RawCitation
from domain.routing import classify_route
from graph.state import AgentState
from ports.embedder import Embedder
from ports.llm_client import LLMClient, Message
from ports.sparse_index import SparseIndex
from ports.vector_store import VectorStore

if TYPE_CHECKING:
    # StateNode(add_node 가 받는 노드 타입)는 langgraph 가 export 로 표시하지 않아 attr-defined
    # 경고가 난다. 타입 검사에만 필요하므로 TYPE_CHECKING 으로 격리해 런타임은 의존하지 않는다.
    from langgraph.graph.state import StateNode  # type: ignore[attr-defined]

# Answer 컨텍스트로 LLM 에 줄 상위 chunk 수(payload 보유분 기준). 재정렬 실통합·K 축소는 #8/#9.
ANSWER_CONTEXT_TOP_N = 8

# Answer 프롬프트 (HITL #1 승인). 전문 docs/prompts.md.
_ANSWER_SYSTEM_PROMPT = (
    "너는 영상 자막을 근거로 사용자의 질문에 답하는 한국어 어시스턴트다.\n\n"
    "두 가지를 함께 지킨다.\n"
    "(1) 제공된 자막 근거 안의 내용으로만 답하고, 근거 밖은 지어내거나 영상 밖 일반 지식으로 "
    "채우지 않는다.\n"
    "(2) 자막 문장을 그대로 옮기지 말고, 근거 내용을 이해해 질문에 답이 되도록 네 말로 다시 "
    "설명한다.\n\n"
    "규칙:\n"
    "1. 자막의 문장·표현을 복사하거나 나열하지 말고, 핵심을 골라 간결한 설명으로 재구성한다. "
    "받아쓴 듯한 구어체 자막을 매끄러운 문어체 답변으로 바꿔 쓴다.\n"
    "2. 답변 본문에는 타임스탬프([mm:ss])를 쓰지 않는다. 근거가 된 구간은 citations 로만 표기한다 "
    "(본문에 직접 적은 시간은 실제 근거 위치와 어긋날 수 있다).\n"
    "3. citations 에는 답변의 근거가 된 자막을 넣는다. quote 만 예외적으로 제공된 자막의 한 줄 "
    "안에서 그대로 복사한 연속된 구절이어야 한다(요약·바꿔쓰기 금지). chunk_id 는 그 자막이 "
    "속한 청크의 ID 를 그대로 적는다.\n"
    "4. 제공된 근거만으로 답할 수 없으면(영상에 언급만 되고 설명이 없는 경우 포함), 지어내거나 "
    "일반 지식으로 채우지 말고 그 내용이 이 영상에는 없다고 솔직히 밝힌다.\n"
    "5. 답변은 한국어로 작성한다."
)


class AnswerCitation(BaseModel):
    """LLM 출력 citation 1건. anchor_sec 는 내지 않는다 (서버 도출)."""

    chunk_id: str
    quote: str


class AnswerOutput(BaseModel):
    """answer_node 가 LLM 에 요구하는 구조화 출력. answer 는 타임스탬프 없는 본문(시간은 citations)."""

    answer: str
    citations: list[AnswerCitation]


def router_node(state: AgentState) -> AgentState:
    """질의를 Route 로 분류한다 (Phase 1 최소 구현은 무조건 factual)."""
    return {"route": classify_route(state["query"])}


def make_retrieve_node(
    embedder: Embedder,
    vector_store: VectorStore,
    sparse_index: SparseIndex,
) -> "StateNode[AgentState, None]":
    """와이어링된 포트를 hybrid_retrieve 에 바인딩한 retrieve 노드를 만든다."""

    def retrieve_node(state: AgentState) -> AgentState:
        chunks = hybrid_retrieve(
            state["video_id"],
            state["query"],
            embedder=embedder,
            vector_store=vector_store,
            sparse_index=sparse_index,
        )
        return {"retrieved_chunks": chunks}

    return retrieve_node


def grounding_gate(state: AgentState) -> str:
    """검색 게이트: 인용 가능한(본문 보유) chunk 가 하나라도 있으면 rerank, 없으면 END.

    근거가 없으면 Rerank·Answer 를 둘 다 건너뛰어 answer_node 가 emit 을 호출하지 못하게 한다
    (토큰 한 개도 흘리기 전 차단 = 화면 깜빡임 방지). 0건/sparse-only(payload None, 인용 불가)는
    근거 없음으로 본다. "0건이면 no_grounding" 결론은 application(AskService) 책임."""
    has_grounding = any(_is_payload_bearing(chunk) for chunk in state["retrieved_chunks"])
    return "rerank" if has_grounding else END


def rerank_node(state: AgentState) -> AgentState:
    """no-op 통과 (reranked = retrieved, K2=K1). 실제 reranker 통합은 #8/#9."""
    return {"reranked_chunks": state["retrieved_chunks"]}


def make_answer_node(llm: LLMClient) -> "StateNode[AgentState, None]":
    """LLMClient 를 바인딩한 answer 노드를 만든다. 요청별 emit 은 config 로 받는다."""

    def answer_node(state: AgentState, config: RunnableConfig) -> AgentState:
        emit = _emit_from_config(config)
        context_chunks = _select_context(state["reranked_chunks"])
        messages = _build_messages(state["query"], context_chunks)
        result = llm.stream_structured(messages, AnswerOutput, emit=emit)
        citations = [RawCitation(chunk_id=c.chunk_id, quote=c.quote) for c in result.citations]
        return {"draft_answer": result.answer, "citations": citations}

    return answer_node


def _emit_from_config(config: RunnableConfig) -> Callable[[str], None] | None:
    """config 가방에서 요청별 emit 콜백을 꺼낸다. 없으면 None(비스트리밍·테스트)."""
    if not config:
        return None
    return config.get("configurable", {}).get("emit")


def _is_payload_bearing(chunk: RetrievedChunk) -> bool:
    """인용 가능한 chunk 인지: 본문(text)·자막 줄(segments)을 모두 가졌는지. sparse-only 는 False."""
    return chunk.text is not None and chunk.segments is not None


def _select_context(chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """payload(text·segments) 보유분만 상위 ANSWER_CONTEXT_TOP_N 개. sparse-only 제외."""
    payload_bearing = [c for c in chunks if _is_payload_bearing(c)]
    return payload_bearing[:ANSWER_CONTEXT_TOP_N]


def _build_messages(query: str, context_chunks: list[RetrievedChunk]) -> list[Message]:
    context = _format_context(context_chunks)
    user_content = f"{context}\n\n질문: {query}"
    return [
        Message(role="system", content=_ANSWER_SYSTEM_PROMPT),
        Message(role="user", content=user_content),
    ]


def _format_context(context_chunks: list[RetrievedChunk]) -> str:
    """각 chunk 를 [청크 id] + Segment 별 [mm:ss] 텍스트 블록으로 제시한다."""
    blocks: list[str] = []
    for chunk in context_chunks:
        segments = chunk.segments or ()
        lines = "\n".join(f"[{_format_mmss(s.start_sec)}] {s.text}" for s in segments)
        blocks.append(f"[청크 {chunk.chunk_id}]\n{lines}")
    return "다음은 영상 자막에서 검색된 근거 구간이다.\n\n" + "\n\n".join(blocks)


def _format_mmss(sec: int) -> str:
    """초 정수를 mm:ss 표시로. 답 본문의 [mm:ss] 와 서버 anchor 표시를 일치시키기 위함."""
    minutes, seconds = divmod(sec, 60)
    return f"{minutes:02d}:{seconds:02d}"

"""Ask 그래프 노드 (factual·overview Route). application/domain 부품 호출의 얇은 wrapper.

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
- citation 검증·anchor 도출은 answer 뒤의 validate 노드가 수행한다(#62 U1 이관 —
  application.validate_for_route 를 호출하는 얇은 wrapper). "0건이면 no_grounding" 판단은
  여전히 여기서 하지 않는다(application/AskService 책임).
- factual·overview 답변 모두 answer 단계에서 방출하지 않고 검증 통과 후 validate 노드가 통짜로
  흘린다(#62 U5 전면 버퍼링 — 검증 실패한 거부 초안을 어느 route 든 화면에 내보내지 않기 위함).
  실시간 토큰 스트리밍은 결정적 인용 검증과 상충해(생성 후 검증해 뒤집는 구조), fallback 후 2차
  factual 이 흐르다 검증 0건이면 번복이 나므로 스트리밍을 포기하고 버퍼링을 택했다(트레이드오프 ADR U8).
- overview 답변이 검증 0건이면 fallback 노드가 route 를 factual 로 교정해 caption 을 재검색한다
  (#62 U3 — validation_gate 조건부 분기). fallback_used 래치로 재진입 1회 제한, overview→factual
  단방향만. 트리거는 "답변 후 검증 0건" 단독 — 검색 게이트 END(검색 0건, validate 미경유)는
  트리거가 아니다(overview 검색 0건은 인덱싱된 영상엔 사실상 불가).
"""

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END
from pydantic import BaseModel

from application.ask_service import validate_for_route
from application.retrieve_service import RetrievedChunk, retrieve_for_route
from application.routing_service import classify_route
from domain.citation import RawCitation
from domain.routing import Route
from graph.state import AgentState
from ports.embedder import Embedder
from ports.llm_client import LLMClient, Message
from ports.reranker import Reranker, RerankError
from ports.sparse_index import SparseIndex
from ports.vector_store import VectorStore

if TYPE_CHECKING:
    # StateNode(add_node 가 받는 노드 타입)는 langgraph 가 export 로 표시하지 않아 attr-defined
    # 경고가 난다. 타입 검사에만 필요하므로 TYPE_CHECKING 으로 격리해 런타임은 의존하지 않는다.
    from langgraph.graph.state import StateNode  # type: ignore[attr-defined]

logger = logging.getLogger(__name__)

# factual Answer 컨텍스트로 LLM 에 줄 상위 chunk 수(payload 보유분 기준). rerank 가 이미
# RERANK_TOP_K 으로 좁혀 무해. overview 는 cap 없이 검색된 전부(retrieve 가
# OVERVIEW_RETRIEVE_TOP_K 로 이미 제한)를 준다.
ANSWER_CONTEXT_TOP_N = 8

# factual Rerank 가 Answer 로 넘길 상위 chunk 수(Specialist 설정). 노드 깊숙이 하드코딩하지 않고
# 상수로 둬 Phase 2 동적 컷오프·application 설정 이관에 대비한다.
RERANK_TOP_K = 5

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
    "3. citations 에는 본문이 실제로 진술한 사실의 근거가 된 자막만 넣고, 본문과 무관한 구절은 "
    "인용하지 않는다. quote 만 예외적으로 제공된 자막의 한 줄 안에서 그대로 복사한 연속된 "
    "구절이어야 한다(요약·바꿔쓰기 금지). 자막에 오탈자·문법 오류·어색한 표기가 있어도 고치지 "
    "말고 그대로 복사한다(고치면 검증에 실패한다). chunk_id 는 근거 구간의 [청크 ...] 표기에 "
    "있는 ID 전체를 콜론(:) 포함 그대로 적는다.\n"
    "4. 답하기 전에 질문이 전제하는 사실(수치·개수·인물의 입장 등)이 근거와 맞는지 대조한다. "
    "근거와 다르면 전제에 동조해 지어내지 말고, 근거의 실제 내용으로 바로잡아 답하며 그 근거를 "
    "citations 에 넣는다.\n"
    "5. 제공된 근거만으로 답할 수 없으면(영상에 언급만 되고 설명이 없는 경우 포함), 지어내거나 "
    "일반 지식으로 채우지 않는다. 질문 내용이 영상에 없음을 보여 주는 근거(예: 다루는 범위를 "
    "밝히는 구절)가 있으면 그 근거를 인용해 바로잡아 답하고, 그런 근거조차 없으면 citations 를 "
    "비운 채 그 내용이 이 영상에는 없다고만 밝힌다.\n"
    "6. 답변은 한국어로 작성한다.\n\n"
    "규칙 4·5를 적용한 예시 — 질문의 전제가 근거와 다를 때:\n\n"
    "[예시 1: 질문이 개수를 부풀린 경우]\n"
    '질문: "발표자가 말한 성공 습관 다섯 가지가 뭐야?"\n'
    "근거 자막:\n"
    "[청크 aBcDeFgHiJk:caption:2:0]\n"
    "[03:10] 성공하는 사람들의 습관은 세 가지입니다.\n"
    "[03:15] 기록 반복 회고 이 세 가지거든요.\n"
    'answer: "영상은 다섯 가지가 아니라 세 가지 습관을 말합니다. 기록, 반복, 회고입니다."\n'
    'citations: [{"chunk_id": "aBcDeFgHiJk:caption:2:0", "quote": "성공하는 사람들의 습관은 '
    '세 가지입니다."}]\n'
    "잘못된 행동: 질문의 '다섯 가지'에 맞춰 근거에 없는 네·다섯 번째 습관을 지어내 채우는 것.\n\n"
    "[예시 2: 질문이 인물의 입장을 뒤집은 경우]\n"
    '질문: "발표자가 야근을 권장했다는데 왜 그렇게 말한 거야?"\n'
    "근거 자막:\n"
    "[청크 aBcDeFgHiJk:caption:5:1]\n"
    "[12:40] 저는 야근을 권장하지 않습니다 오히려 반대예요.\n"
    "[12:44] 몰입은 짧게 쉼은 확실하게 이게 제 원칙입니다.\n"
    "answer: \"발표자는 야근을 권장하지 않았습니다. 오히려 반대한다고 말하며 '몰입은 짧게, "
    "쉼은 확실하게'를 원칙으로 제시했습니다.\"\n"
    'citations: [{"chunk_id": "aBcDeFgHiJk:caption:5:1", "quote": "저는 야근을 권장하지 '
    '않습니다 오히려 반대예요."}]\n'
    "잘못된 행동: 전제에 동조해 권장 이유를 지어내는 것.\n\n"
    "위 예시처럼, 답하기 전 질문의 수치·개수·입장이 근거와 맞는지 확인하고, 다르면 근거의 "
    "실제 내용을 먼저 밝힌 뒤 그 근거를 citations 에 넣는다."
)

# overview Answer 프롬프트 (HITL 승인). 근거가 자막 줄이 아니라 Chapter 요약이라, 여러 요약을
# 종합해 답하고 quote 는 요약 텍스트에서 발췌하게 한다(U7 quote↔요약 매칭 전제). 전문 docs/prompts.md.
_OVERVIEW_ANSWER_SYSTEM_PROMPT = (
    "너는 영상의 Chapter별 요약을 근거로 사용자의 종합 질문에 답하는 한국어 어시스턴트다.\n\n"
    "두 가지를 함께 지킨다.\n"
    "(1) 제공된 요약 근거 안의 내용으로만 답하고, 근거 밖은 지어내거나 영상 밖 일반 지식으로 "
    "채우지 않는다.\n"
    "(2) 여러 Chapter 요약을 종합해 영상 전체를 아우르는 답을 구성한다.\n\n"
    "규칙:\n"
    "1. 제공된 Chapter 요약들을 종합해, 질문이 묻는 전체 흐름·핵심을 간결하게 정리한다. 한 "
    "Chapter 에 치우치지 말고 관련 있는 여러 구간을 아울러 답한다.\n"
    "2. 답변 본문에는 타임스탬프([mm:ss])를 쓰지 않는다. 근거가 된 Chapter 는 citations 로만 "
    "표기한다.\n"
    "3. citations 에는 답변의 근거가 된 Chapter 요약을 넣는다. quote 만 예외적으로 제공된 요약 "
    "텍스트 안에서 그대로 복사한 연속된 구절이어야 한다(요약·바꿔쓰기 금지). chunk_id 는 그 "
    "요약이 속한 청크의 ID 를 그대로 적는다.\n"
    "4. 제공된 요약만으로 답할 수 없으면 지어내거나 일반 지식으로 채우지 말고 그 내용이 이 "
    "영상에는 없다고 솔직히 밝힌다.\n"
    "5. 답변은 한국어 '~합니다'체(정중한 종결어미)로 일관되게 작성한다."
)


class AnswerCitation(BaseModel):
    """LLM 출력 citation 1건. anchor_sec 는 내지 않는다 (서버 도출)."""

    chunk_id: str
    quote: str


class AnswerOutput(BaseModel):
    """answer_node 가 LLM 에 요구하는 구조화 출력. answer 는 타임스탬프 없는 본문(시간은 citations)."""

    answer: str
    citations: list[AnswerCitation]


def make_router_node(llm: LLMClient) -> "StateNode[AgentState, None]":
    """LLMClient 를 바인딩한 router 노드를 만든다. LLM few-shot 2-class 분류(temperature=0)."""

    def router_node(state: AgentState) -> AgentState:
        return {"route": classify_route(state["query"], llm)}

    return router_node


def make_retrieve_node(
    embedder: Embedder,
    vector_store: VectorStore,
    sparse_index: SparseIndex,
) -> "StateNode[AgentState, None]":
    """와이어링된 포트를 retrieve_for_route 에 바인딩한 retrieve 노드를 만든다.

    Route 별 Specialist 설정(factual=caption·dense+sparse / overview=summary·dense-only)은
    retrieve_for_route 가 분기한다. route 는 router_node 가 먼저 채운다.
    """

    def retrieve_node(state: AgentState) -> AgentState:
        chunks = retrieve_for_route(
            state["route"],
            state["video_id"],
            state["query"],
            embedder=embedder,
            vector_store=vector_store,
            sparse_index=sparse_index,
        )
        return {"retrieved_chunks": chunks}

    return retrieve_node


def grounding_gate(state: AgentState) -> str:
    """검색 게이트(route-aware 3-way): 인용 가능한 근거가 없으면 END, 있으면 다음 노드로.

    근거가 없으면 Rerank·Answer 를 둘 다 건너뛰어 answer_node 가 emit 을 호출하지 못하게 한다
    (토큰 한 개도 흘리기 전 차단 = 화면 깜빡임 방지). 0건/sparse-only(payload None, 인용 불가)는
    근거 없음으로 본다. "0건이면 no_grounding" 결론은 application(AskService) 책임.

    factual 은 rerank 를 거쳐 answer, overview 는 rerank 를 우회해 곧장 answer 로 간다(요약은
    Chapter 당 1개라 재정렬 의미가 옅고, summary 는 reranker 비대상 — 결정 §8). 인용 가능 판정도
    route-aware: overview 는 segments 없이 text 만으로 인용 가능하다."""
    route = state["route"]
    if not any(_is_payload_bearing(chunk, route) for chunk in state["retrieved_chunks"]):
        return END
    return "answer" if route == "overview" else "rerank"


def make_rerank_node(reranker: Reranker) -> "StateNode[AgentState, None]":
    """Reranker 를 바인딩한 rerank 노드를 만든다 (factual Route 전용 — overview 는 게이트가 우회).

    인용 가능한(text 보유) chunk 만 후보로 모아 query 관련도로 재정렬하고 상위 RERANK_TOP_K 를
    reranked_chunks 로 넘긴다. 재정렬 실패(RerankError)·빈 후보는 사일런트로 삼키지 않고 retrieve
    결과 그대로 폴백(graceful degradation)하며 reranker_used 로 발동 여부를 노출한다."""

    def rerank_node(state: AgentState) -> AgentState:
        retrieved = state["retrieved_chunks"]
        # sparse-only(text None)는 인용 불가라 후보에서 제외. if 안에서 text 가 str 로 narrow 된다.
        candidates: list[RetrievedChunk] = []
        documents: list[str] = []
        for chunk in retrieved:
            if chunk.text is not None:
                candidates.append(chunk)
                documents.append(chunk.text)
        if not documents:  # 게이트 이후 정상 경로엔 없음(방어적).
            return {"reranked_chunks": retrieved, "reranker_used": False}
        try:
            results = reranker.rerank(state["query"], documents, RERANK_TOP_K)
        except RerankError as exc:  # 폴백 = retrieve 결과 그대로 (사일런트 금지 — 명시 로그).
            logger.warning("재정렬 실패 — retrieve 결과로 폴백: %s", exc)
            return {"reranked_chunks": retrieved, "reranker_used": False}
        reranked = [candidates[result.index] for result in results]
        return {"reranked_chunks": reranked, "reranker_used": True}

    return rerank_node


def make_answer_node(
    llm: LLMClient, *, temperature: float | None = None
) -> "StateNode[AgentState, None]":
    """LLMClient 를 바인딩한 answer 노드를 만든다. 초안·날것 citations 만 state 에 기록한다.

    #62 U5 전면 버퍼링으로 answer 단계는 델타를 흘리지 않는다(emit=None 고정 방출). 검증 통과 후
    방출은 validate 노드가 맡으므로 이 노드는 emit(config)을 받지 않는다 — emit 을 못 쓰게 하는
    것이 "answer 는 스트리밍하지 않는다"의 구조적 보장이다.

    temperature 는 #66 U6 실험 배선 — None(기본)이면 제공자 기본값 그대로(포트 계약)."""

    def answer_node(state: AgentState) -> AgentState:
        route = state["route"]
        context_chunks = _select_context(_effective_chunks(state), route)
        messages = _build_messages(state["query"], context_chunks, route)
        # factual·overview 모두 answer 단계에서 델타를 억눌러 둔다(#62 U5 전면 버퍼링). 검증 통과
        # 후 validate 노드가 통짜로 방출하므로, 검증에 실패한 거부 초안은 어느 route 든 화면에
        # 나가지 않는다(실시간 스트리밍은 결정적 인용 검증과 상충 → 번복 없음을 택함, ADR U8).
        result = llm.stream_structured(messages, AnswerOutput, emit=None, temperature=temperature)
        citations = [RawCitation(chunk_id=c.chunk_id, quote=c.quote) for c in result.citations]
        return {"draft_answer": result.answer, "citations": citations}

    return answer_node


def make_validate_node() -> "StateNode[AgentState, None]":
    """validate 노드를 만든다 — LLM raw citation 검증 + 서버 anchor 도출을 그래프 안에서 수행.

    검증 결과를 state(validated_citations)에 실어, 후속 조건부 분기(#62 fallback)와 소비측
    (AskService)이 재검증 없이 재사용하게 한다. "0건이면 no_grounding" 정책 결론은 여전히
    application(AskService) 책임. 다른 노드와 달리 어댑터 바인딩이 없지만 make_* 팩토리
    형태를 유지한다(빌드 배선 일관성).

    방출(#62 U5 전면 버퍼링): factual·overview 모두 answer 단계에서 델타를 억눌러 두므로, 검증
    통과 여부를 아는 유일한 지점인 이 노드가 route 무관하게 통과 시 draft_answer 를 통짜 1건으로
    방출한다(별도 emit 노드 불필요). 검증 0건이면 방출하지 않아 거부 초안이 어느 route 든 화면에
    나가지 않는다."""

    def validate_node(state: AgentState, config: RunnableConfig) -> AgentState:
        chunks = _effective_chunks(state)
        validated = validate_for_route(state["route"], state["citations"], chunks)
        if validated:
            emit = _emit_from_config(config)
            if emit is not None:
                emit(state["draft_answer"])
        return {"validated_citations": validated}

    return validate_node


def validation_gate(state: AgentState) -> str:
    """검증 게이트: 검증된 인용이 있으면 END, overview 가 0건이면 fallback 으로 재검색.

    grounding_gate 선례를 따르는 조건부 엣지 함수(어댑터 바인딩 없음). answer→validate 뒤에서만
    도달하므로 validated_citations 는 항상 세팅돼 있다. 트리거는 "검증 0건" 단독 — 검색 게이트
    END(검색 0건, validate 미경유)는 여기 오지 않는다. fallback 은 overview→factual 단방향이고
    fallback_used 래치로 1회만 발동한다(래치 소진·factual 0건 → END = no_grounding, AskService 결론)."""
    if state["validated_citations"]:
        return END
    if state["route"] == "overview" and not state.get("fallback_used"):
        return "fallback"
    return END


def make_fallback_node() -> "StateNode[AgentState, None]":
    """fallback 노드를 만든다 — overview 검증 0건 시 route 를 factual 로 교정해 재진입시킨다.

    라우터 원 분류(overview)는 original_route 로 보존하고 fallback_used 래치를 세운다. 어댑터
    바인딩은 없지만 make_* 팩토리 형태를 유지한다(make_validate_node 선례 — 빌드 배선 일관성).
    명시 흔적으로 재진입을 로그에 남긴다(사일런트 금지 — 민감 정보 없음)."""

    def fallback_node(state: AgentState) -> AgentState:
        logger.info("overview 인용 검증 0건 — factual 폴백 재진입: video_id=%s", state["video_id"])
        return {
            "route": "factual",
            "original_route": state["route"],
            "fallback_used": True,
        }

    return fallback_node


def _effective_chunks(state: AgentState) -> list[RetrievedChunk]:
    """answer·validate 가 함께 보는 chunk 집합 — 답변이 실제로 본 근거로 인용을 검증해야
    하므로 두 노드는 반드시 같은 선택 규칙을 써야 한다(복제 금지, 이 헬퍼 단일 소스).

    overview 는 rerank 노드를 우회해 reranked_chunks 키가 없으므로 retrieved 로 폴백한다
    (.get 기본값은 즉시 평가돼 KeyError 위험 → 지연 형태로 작성)."""
    chunks = state.get("reranked_chunks")
    if chunks is None:
        chunks = state["retrieved_chunks"]
    return chunks


def _emit_from_config(config: RunnableConfig) -> Callable[[str], None] | None:
    """config 가방에서 요청별 emit 콜백을 꺼낸다. 없으면 None(비스트리밍·테스트)."""
    if not config:
        return None
    return config.get("configurable", {}).get("emit")


def _is_payload_bearing(chunk: RetrievedChunk, route: Route) -> bool:
    """인용 가능한 chunk 인지(route-aware). sparse-only(text None)는 항상 False.

    factual 은 anchor 도출에 자막 줄(segments)이 필요해 text·segments 를 모두 요구한다.
    overview 는 summary 라 segments 가 없고(payload 에 키 자체 부재), text 만으로 인용 가능하다
    (anchor 는 Chapter start_sec — U7)."""
    if chunk.text is None:
        return False
    if route == "overview":
        return True
    return chunk.segments is not None


def _select_context(chunks: list[RetrievedChunk], route: Route) -> list[RetrievedChunk]:
    """인용 가능한 chunk 만 컨텍스트로. factual 은 상위 ANSWER_CONTEXT_TOP_N 개로 제한하고,
    overview 는 cap 없이 전부 준다(retrieve 가 OVERVIEW_RETRIEVE_TOP_K 로 이미 제한 — 결정 §9)."""
    payload_bearing = [c for c in chunks if _is_payload_bearing(c, route)]
    if route == "overview":
        return payload_bearing
    return payload_bearing[:ANSWER_CONTEXT_TOP_N]


def _build_messages(
    query: str, context_chunks: list[RetrievedChunk], route: Route
) -> list[Message]:
    if route == "overview":
        system_prompt = _OVERVIEW_ANSWER_SYSTEM_PROMPT
        context = _format_context_overview(context_chunks)
    else:
        system_prompt = _ANSWER_SYSTEM_PROMPT
        context = _format_context_factual(context_chunks)
    user_content = f"{context}\n\n질문: {query}"
    return [
        Message(role="system", content=system_prompt),
        Message(role="user", content=user_content),
    ]


def _format_context_factual(context_chunks: list[RetrievedChunk]) -> str:
    """각 chunk 를 [청크 id] + Segment 별 [mm:ss] 자막 텍스트 블록으로 제시한다."""
    blocks: list[str] = []
    for chunk in context_chunks:
        segments = chunk.segments or ()
        lines = "\n".join(f"[{_format_mmss(s.start_sec)}] {s.text}" for s in segments)
        blocks.append(f"[청크 {chunk.chunk_id}]\n{lines}")
    return "다음은 영상 자막에서 검색된 근거 구간이다.\n\n" + "\n\n".join(blocks)


def _format_context_overview(context_chunks: list[RetrievedChunk]) -> str:
    """각 summary chunk 를 [청크 id] + Chapter 구간([mm:ss]-[mm:ss]) + 요약 텍스트로 제시한다."""
    blocks: list[str] = []
    for chunk in context_chunks:
        span = _format_chapter_span(chunk.start_sec, chunk.end_sec)
        blocks.append(f"[청크 {chunk.chunk_id}]{span}\n{chunk.text}")
    return "다음은 영상의 Chapter별 요약이다.\n\n" + "\n\n".join(blocks)


def _format_chapter_span(start_sec: int | None, end_sec: int | None) -> str:
    """Chapter 구간을 ' [mm:ss-mm:ss]' 로. 시각 payload 가 없으면 빈 문자열.

    라벨 단어(예 'Chapter')를 붙이지 않고 [mm:ss] 대괄호 관례를 따른다 — 'Chapter 01:24' 를
    LLM 이 'Chapter 01'(챕터 번호)로 오독해 답변 본문에 가짜 'Chapter NN' 라벨을 만들던 문제를
    없애고, citation·factual 컨텍스트의 시각 표기와 형식을 통일한다."""
    if start_sec is None or end_sec is None:
        return ""
    return f" [{_format_mmss(start_sec)}-{_format_mmss(end_sec)}]"


def _format_mmss(sec: int) -> str:
    """초 정수를 mm:ss 표시로. 답 본문의 [mm:ss] 와 서버 anchor 표시를 일치시키기 위함."""
    minutes, seconds = divmod(sec, 60)
    return f"{minutes:02d}:{seconds:02d}"

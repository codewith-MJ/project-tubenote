"""Ask 그래프 공유 상태 (LangGraph AgentState).

노드들이 엣지 순서대로 채우는 공유 dict. query/user_id/video_id 는 입력이고 나머지는
노드 산출이라 total=False (초기 invoke 는 입력 키만 줌, 노드가 점진적으로 채움).

citations 는 LLM 이 낸 날것(RawCitation, {chunk_id, quote})이고, 검증·anchor 도출을 거친
결과는 validate 노드가 validated_citations 에 담는다(#62 U1 — 후속 fallback 분기가 그래프
안에서 검증 결과를 보게 하기 위함). "0건이면 no_grounding" 정책 판단은 여전히
application(AskService)이 graph 실행 후 수행한다(graph/노드는 부품 호출, 정책은
application — CLAUDE §3.2).

overview 답변이 인용 검증 0건이면 fallback 노드가 route 를 factual 로 교정해 caption 을
재검색한다(#62 U3). 이때 라우터 원 분류는 original_route 로 보존하고, fallback_used 래치로
재진입을 1회로 제한한다. 두 키는 fallback 이 걸렸을 때만 존재하고 소비측은 .get 으로 읽는다.
"""

from typing import TypedDict

from application.retrieve_service import RetrievedChunk
from domain.citation import Citation, RawCitation
from domain.routing import Route


class AgentState(TypedDict, total=False):
    query: str
    user_id: str
    video_id: str
    route: Route
    retrieved_chunks: list[RetrievedChunk]
    reranked_chunks: list[RetrievedChunk]
    # rerank 노드가 실제로 재정렬했는지(성공=True / 실패·빈 후보 폴백=False). overview 는 rerank 를
    # 우회해 키 부재 → 소비측(AskService)이 기본값 False 로 읽는다.
    reranker_used: bool
    draft_answer: str
    citations: list[RawCitation]
    # validate 노드 산출(검증 통과 + anchor 도출). 게이트 END 경로는 validate 미경유 → 키 부재
    # → 소비측(AskService)이 .get 기본값 [] 로 읽어 "인용 0건" 과 자연 일치한다.
    validated_citations: list[Citation]
    # #62 U3 fallback: overview 검증 0건 시 fallback 노드가 채운다. original_route 는 라우터 원
    # 분류(overview) 보존, fallback_used 는 1회 래치(키 부재 = 미발동 = False). 소비측은 .get.
    original_route: Route
    fallback_used: bool

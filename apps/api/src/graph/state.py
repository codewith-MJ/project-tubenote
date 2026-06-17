"""Ask 그래프 공유 상태 (LangGraph AgentState).

노드들이 엣지 순서대로 채우는 공유 dict. query/user_id/video_id 는 입력이고 나머지는
노드 산출이라 total=False (초기 invoke 는 입력 키만 줌, 노드가 점진적으로 채움).

citations 는 LLM 이 낸 날것(RawCitation, {chunk_id, quote})만 담는다. anchor 도출·검증과
"0건이면 no_grounding" 정책 판단은 application(AskService)이 graph 실행 후 수행한다
(graph/노드는 부품 호출, 정책은 application — CLAUDE §3.2).
"""

from typing import TypedDict

from application.retrieve_service import RetrievedChunk
from domain.citation import RawCitation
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

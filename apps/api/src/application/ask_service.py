"""AskService — Ask 그래프를 감싸는 유즈케이스 (no_grounding 정책 결론·히스토리 영속화).

graph 는 부품 호출만 하고 정책 판단은 남겨 둔다(graph/state.py 주석). citation 검증·anchor
도출은 그래프 validate 노드가 수행하고(#62 U1 이관 — 이 모듈의 validate_for_route 를 호출),
이 서비스는 그래프 실행 후 그 산출(validated_citations)을 재검증 없이 읽어 "유효 citation
0건이면 no_grounding" 을 결론낸다. 검색 게이트(근거 0건이면 토큰 흘리기 전 차단)도 그래프
조건부 엣지가 수행하며, 그 경로는 validate 미경유 = 키 부재 = 인용 0건으로 같은 결론에 닿는다.

스트리밍은 호출자가 넘긴 emit 콜백으로 흘리고 종료 시 결과 객체를 반환한다. factual·overview
모두 answer_node 는 델타를 흘리지 않고, 검증 통과 후 validate 노드가 통짜로 방출한다(#62 U5
전면 버퍼링 — 검증 실패한 거부 초안은 어느 route 든 방출되지 않는다). 동기→비동기(SSE) 변환·
delta 프레이밍은 transport(api/U7)가 담당한다.

no_grounding 세 경우(게이트 차단 / factual 사후 citation 0 / overview 사후 citation 0)는 동일한
AskNoGrounding 으로 귀결된다. 전면 버퍼링이라 화면 노출은 route 무관하게 일관된다: 검증 통과
전에는 어느 route 든 델타가 흐르지 않으므로, no_grounding 이면 화면에 아무 델타도 나가지 않는다.

fallback(overview→factual, #62 U3) 산출인 original_route/fallback_used 는 성공·no_grounding 두
결과 경로의 ask_history row 와 AskSuccess 반환 객체에 함께 실어, 라우터 원 분류와 폴백 발동을
노출·기록한다(done 프레임 노출은 api/routers/ask.py, #62 U6). 미발동이면 None/False.

외부 의존(LLM·retrieve) 자체의 실패는 graph.invoke 가 throw 하며, 여기서 잡지 않고 전파한다
(catch-all 금지 — 사일런트 실패 방지, api 레이어가 HTTP/error 로 매핑).
"""

import logging
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from uuid import uuid4

from langgraph.graph.state import CompiledStateGraph
from langsmith import traceable

from application.retrieve_service import RetrievedChunk
from domain.citation import (
    Citation,
    CitationCandidate,
    RawCitation,
    SummaryCitationCandidate,
    validate_citations,
    validate_summary_citations,
)
from domain.routing import Route
from graph.state import AgentState
from ports.ask_history_store import AskHistoryRecord, AskHistoryStore

logger = logging.getLogger(__name__)

# ask_history.save 시도 횟수(최초 1회 + 재시도 1회). best-effort 정책 — 초과 실패 시 로그만 남긴다.
_SAVE_ATTEMPTS = 2


@dataclass(frozen=True)
class AskSuccess:
    """근거 있는 답변 완료. citations 의 anchor_sec 은 서버 도출(매칭 Segment.start_sec)."""

    ask_id: str  # ask_history row 식별자. done 프레임에 노출해 FE 히스토리 매핑·재현에 쓴다.
    route: Route
    citations: list[Citation]
    latency_ms: int
    # 이 답변이 재정렬을 거쳤는지(실패·우회 시 False). 폴백을 클라이언트가 알 수 있게 노출한다.
    reranker_used: bool
    # overview→factual fallback(#62) 기록. route 는 교정된 factual, original_route 가 라우터 원
    # 분류(overview)를 보존한다. fallback 미발동이면 None/False(키 부재 = .get 기본값과 일치).
    original_route: Route | None = None
    fallback_used: bool = False


@dataclass(frozen=True)
class AskNoGrounding:
    """근거 부족으로 답을 확정하지 못함. 사용자 재시도 안내용(retryable)."""

    retryable: bool = True
    error_code: str = "no_grounding"


AskResult = AskSuccess | AskNoGrounding


@traceable(name="ask")
def ask(
    graph: CompiledStateGraph[AgentState],
    user_id: str,
    video_id: str,
    query: str,
    *,
    history_store: AskHistoryStore,
    emit: Callable[[str], None] | None = None,
) -> AskResult:
    """그래프를 실행하고 검증된 citation(validated_citations)으로 답변 결과를 돌려준다.

    세 결과 경로(성공·no_grounding·인프라오류)를 모두 ask_history 에 저장한다(평가 재현·디버깅).
    저장은 best-effort — 이미 전달된 답변을 깨뜨리지 않도록 실패해도 로그만 남긴다(_save_best_effort).
    인프라오류는 error row 저장 후 원 예외를 그대로 전파한다(사일런트 실패 금지).
    """
    start = time.monotonic()
    ask_id = str(uuid4())
    try:
        state = graph.invoke(
            {"query": query, "user_id": user_id, "video_id": video_id},
            config={"configurable": {"emit": emit}},
        )
    except Exception:
        # 인프라오류(LLM·retrieve 등) — error row 저장 후 원 예외 전파(api 가 internal_error 로 매핑).
        latency_ms = int((time.monotonic() - start) * 1000)
        _save_best_effort(
            history_store,
            AskHistoryRecord(
                ask_id=ask_id,
                user_id=user_id,
                video_id=video_id,
                query=query,
                answer=None,
                citations=None,
                route=None,
                latency_ms=latency_ms,
                error_code="internal_error",
            ),
        )
        raise
    route = state["route"]
    # 검증은 그래프 validate 노드가 수행(#62 U1 이관) — 여기선 산출만 읽고 재검증하지 않는다.
    # 게이트 END 경로는 validate 미경유 → 키 부재 → [] = "인용 0건" 과 자연 일치.
    validated = state.get("validated_citations", [])
    latency_ms = int((time.monotonic() - start) * 1000)
    # overview 는 rerank 를 우회해 키가 없으므로 False(재정렬 안 거침). route 가 우회·실패를 구분한다.
    reranker_used = state.get("reranker_used", False)
    # fallback 산출(#62 U3) 판독 — 키 부재(미발동)면 None/False. 성공·no_grounding row 와 반환
    # 객체·done 프레임(#62 U6)에 함께 실어 라우터 원 분류와 폴백 발동을 노출·기록한다.
    original_route = state.get("original_route")
    fallback_used = state.get("fallback_used", False)

    if not validated:
        # no_grounding: 게이트 차단(델타 전)이면 draft_answer 부재 → None, 사후 실패면 초안 보존.
        _save_best_effort(
            history_store,
            AskHistoryRecord(
                ask_id=ask_id,
                user_id=user_id,
                video_id=video_id,
                query=query,
                answer=state.get("draft_answer"),
                citations=None,
                route=route,
                latency_ms=latency_ms,
                error_code="no_grounding",
                original_route=original_route,
                fallback_used=fallback_used,
            ),
        )
        return AskNoGrounding()
    _save_best_effort(
        history_store,
        AskHistoryRecord(
            ask_id=ask_id,
            user_id=user_id,
            video_id=video_id,
            query=query,
            answer=state["draft_answer"],
            citations=[asdict(c) for c in validated],
            route=route,
            latency_ms=latency_ms,
            error_code=None,
            original_route=original_route,
            fallback_used=fallback_used,
        ),
    )
    return AskSuccess(
        ask_id=ask_id,
        route=route,
        citations=validated,
        latency_ms=latency_ms,
        reranker_used=reranker_used,
        original_route=original_route,
        fallback_used=fallback_used,
    )


def _save_best_effort(history_store: AskHistoryStore, record: AskHistoryRecord) -> None:
    """ask_history 저장을 best-effort(최초 1회 + 재시도 1회)로 시도한다.

    저장 실패가 이미 전달된 답변을 깨뜨리면 안 되므로, 모든 시도가 실패하면 logger.error 로 흔적만
    남기고 반환한다. 이 broad except 는 의도된 복원력 경계다 — 명시 로그를 남기므로 사일런트 실패가
    아니고(루트 §1), application 이 어댑터 구현(sqlalchemy) 예외 타입에 의존하지 않도록 넓게 잡는다.
    """
    for attempt in range(1, _SAVE_ATTEMPTS + 1):
        try:
            history_store.save(record)
            return
        except Exception:  # best-effort 경계 — 마지막 시도 실패 시 아래에서 명시 로그
            if attempt == _SAVE_ATTEMPTS:
                logger.error(
                    "ask_history 저장 실패(재시도 후 포기): ask_id=%s video_id=%s error_code=%s",
                    record.ask_id,
                    record.video_id,
                    record.error_code,
                )


def validate_for_route(
    route: Route,
    raw_citations: list[RawCitation],
    chunks: list[RetrievedChunk],
) -> list[Citation]:
    """Route 별로 인용 후보를 구성해 검증한다.

    factual 은 자막 줄(segments) 매칭으로 anchor 를 도출하고, overview 는 요약 텍스트 매칭으로
    통과시키되 anchor 를 Chapter 시작 시각(start_sec)으로 둔다. sparse-only(payload None)는
    어느 경로에서도 인용 후보가 되지 못한다.
    """
    if route == "overview":
        candidates = [
            SummaryCitationCandidate(chunk_id=c.chunk_id, text=c.text, start_sec=c.start_sec)
            for c in chunks
            if c.text is not None and c.start_sec is not None
        ]
        return validate_summary_citations(raw_citations, candidates)

    factual_candidates = [
        CitationCandidate(chunk_id=c.chunk_id, segments=c.segments)
        for c in chunks
        if c.segments is not None
    ]
    validated = validate_citations(raw_citations, factual_candidates)
    _log_rescued_citations(raw_citations, validated)
    return validated


def _log_rescued_citations(raw_citations: list[RawCitation], validated: list[Citation]) -> None:
    """chunk_id 역산 구제(#66 U5b) 발동 건수를 경고 로그로 남긴다 — 조용한 수리 금지.

    구제가 LLM 의 chunk_id 오기를 화면에서 지워 주므로, 오기 빈도가 늘어도 지표가 조용히
    좋아 보이는 위장이 생긴다. 통과 인용 중 (chunk_id, quote) 쌍이 신고값과 다른 건수를 세어
    드리프트를 관측 가능하게 유지한다(질문·본문 등 민감 정보는 남기지 않는다).
    """
    claimed_pairs = {(raw.chunk_id, raw.quote) for raw in raw_citations}
    rescued = sum(1 for c in validated if (c.chunk_id, c.quote) not in claimed_pairs)
    if rescued:
        logger.warning(
            "인용 chunk_id 역산 구제 %d건 — LLM 신고 chunk_id 와 실제 매칭 청크 불일치", rescued
        )

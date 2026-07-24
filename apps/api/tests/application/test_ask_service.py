"""AskService 테스트 — fake 포트로 실제 build_ask_graph 를 통과시켜 정책을 검증한다.

검증 대상(U6 정책):
- 검색 게이트: 인용 가능한 근거 0건이면 토큰 한 개도 흘리기 전(emit 미호출) no_grounding.
- 사후 안전망: 게이트는 통과했으나 유효 citation 0건이면 no_grounding(factual 도 #62 U5 전면
  버퍼링이라 검증 실패 시 델타가 흐르지 않는다 — 초안만 state 에 보존).
- 정상: 검증 통과 후 validate 가 통짜 1건 방출(델타 == 답 전체), anchor 는 매칭 Segment.start_sec
  (서버 도출), route=factual.
- emit=None 도 정상 동작(비스트리밍 호출).
"""

from typing import Any

import pytest
from pydantic import BaseModel

from application.ask_service import AskNoGrounding, AskSuccess, ask, validate_for_route
from application.retrieve_service import RetrievedChunk
from domain.citation import Citation, RawCitation
from domain.models import Segment
from graph.build import build_ask_graph
from ports.ask_history_store import AskHistoryRecord
from ports.embedder import EmbeddingError
from ports.llm_client import Message
from ports.reranker import RerankResult
from ports.vector_store import SearchHit

VIDEO_ID = "dQw4w9WgXcQ"
QUERY = "useEffect 는 언제 실행되나요?"
ANSWER = "useEffect 는 렌더링 후에 실행됩니다 [00:18]"
QUOTE = "useEffect 는 렌더링 후에 실행됩니다"


class _FakeEmbedder:
    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.1, 0.2, 0.3] for _ in texts]


class _FakeVectorStore:
    def __init__(self, hits: list[SearchHit]) -> None:
        self._hits = hits

    def search(
        self, query_vector: Any, *, video_id: str, source: str, top_k: int
    ) -> list[SearchHit]:
        return self._hits


class _FakeSparseIndex:
    def __init__(self, results: list[tuple[str, float]]) -> None:
        self._results = results

    def search(self, video_id: str, query: str, top_k: int) -> list[tuple[str, float]]:
        return self._results


class _FakeLLM:
    def __init__(
        self, *, answer: str, citations: list[tuple[str, str]], route: str = "factual"
    ) -> None:
        self._answer = answer
        self._citations = citations
        self._route = route

    def complete(
        self, messages: list[Message], schema: Any = None, *, temperature: float | None = None
    ) -> Any:
        # router 의 LLM 분류용. answer 는 stream_structured 만 사용.
        return schema(route=self._route)

    def stream_structured(
        self,
        messages: list[Message],
        schema: type[BaseModel],
        *,
        emit: Any = None,
        text_field: str = "answer",
        temperature: float | None = None,
    ) -> BaseModel:
        return schema(
            answer=self._answer,
            citations=[{"chunk_id": cid, "quote": q} for cid, q in self._citations],
        )


def _hit(chunk_id: str, *, start: int, end: int, text: str) -> SearchHit:
    return SearchHit(
        chunk_id=chunk_id,
        video_id=VIDEO_ID,
        chapter_index=0,
        start_sec=start,
        end_sec=end,
        text=text,
        source="caption",
        segments=(Segment(start_sec=start, end_sec=end, text=text),),
        score=1.0,
    )


def _summary_hit(chunk_id: str, *, start: int, end: int, text: str) -> SearchHit:
    """summary chunk(Chapter 요약) — segments 없음(요약은 Chapter당 1개), source=summary."""
    return SearchHit(
        chunk_id=chunk_id,
        video_id=VIDEO_ID,
        chapter_index=1,
        start_sec=start,
        end_sec=end,
        text=text,
        source="summary",
        segments=None,
        score=1.0,
    )


class _IdentityReranker:
    """입력 순서를 유지하며 상위 top_k 를 돌려주는 가짜 reranker(정책 검증엔 순서 무관)."""

    def rerank(self, query: str, documents: list[str], top_k: int) -> list[RerankResult]:
        ranked = [
            RerankResult(index=i, score=float(len(documents) - i)) for i in range(len(documents))
        ]
        return ranked[:top_k]


class _FakeAskHistoryStore:
    """저장된 레코드를 모아두는 fake — 영속화 호출과 필드를 검증한다."""

    def __init__(self) -> None:
        self.saved: list[AskHistoryRecord] = []

    def save(self, record: AskHistoryRecord) -> None:
        self.saved.append(record)


class _FailingAskHistoryStore:
    """save 가 항상 실패하는 fake — best-effort 정책(답변 안 깨짐) 검증용."""

    def save(self, record: AskHistoryRecord) -> None:
        raise RuntimeError("simulated DB failure")


class _FailOnceAskHistoryStore:
    """첫 save 만 실패하고 다음 호출은 성공하는 fake — 재시도(1회) 실동작 검증용."""

    def __init__(self) -> None:
        self.calls = 0
        self.saved: list[AskHistoryRecord] = []

    def save(self, record: AskHistoryRecord) -> None:
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("simulated transient failure")
        self.saved.append(record)


class _RaisingEmbedder:
    """embed 가 EmbeddingError 를 던지는 fake — 인프라오류 경로(graph.invoke throw) 유발용."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise EmbeddingError("simulated embedding failure")


def _graph(*, hits: list[SearchHit], sparse: list[tuple[str, float]], llm: _FakeLLM) -> Any:
    return build_ask_graph(
        embedder=_FakeEmbedder(),
        vector_store=_FakeVectorStore(hits),
        sparse_index=_FakeSparseIndex(sparse),
        llm=llm,
        reranker=_IdentityReranker(),
    )


def _ask(*, hits, sparse, citations, emit=None, history_store=None):
    store = history_store if history_store is not None else _FakeAskHistoryStore()
    graph = _graph(hits=hits, sparse=sparse, llm=_FakeLLM(answer=ANSWER, citations=citations))
    return ask(graph, "u1", VIDEO_ID, QUERY, history_store=store, emit=emit)


def test_no_results_gives_no_grounding_before_streaming() -> None:
    received: list[str] = []
    result = _ask(hits=[], sparse=[], citations=[("c1", QUOTE)], emit=received.append)

    assert received == []  # 토큰 한 개도 흘리기 전 차단
    assert isinstance(result, AskNoGrounding)
    assert result.retryable is True
    assert result.error_code == "no_grounding"


def test_sparse_only_chunk_gives_no_grounding() -> None:
    received: list[str] = []
    # dense 미등장 → c9 는 payload(text/segments)=None, 인용 불가 → 근거 없음.
    result = _ask(hits=[], sparse=[("c9", 1.0)], citations=[("c9", QUOTE)], emit=received.append)

    assert received == []
    assert isinstance(result, AskNoGrounding)


def test_grounded_answer_emits_after_validation_and_derives_anchor() -> None:
    received: list[str] = []
    result = _ask(
        hits=[_hit("c1", start=18, end=24, text=QUOTE)],
        sparse=[("c1", 2.0)],
        citations=[("c1", QUOTE)],
        emit=received.append,
    )

    assert received == [ANSWER]  # factual 도 검증 통과 후 validate 가 통짜 1건 방출(#62 U5)
    assert isinstance(result, AskSuccess)
    assert result.route == "factual"
    assert result.reranker_used is True  # factual 은 rerank 노드를 거친다
    assert len(result.citations) == 1
    assert result.citations[0].chunk_id == "c1"
    assert result.citations[0].anchor_sec == 18  # 매칭 Segment.start_sec, 서버 도출
    assert result.latency_ms >= 0
    assert isinstance(result.ask_id, str) and result.ask_id  # 히스토리 매핑용 식별자 노출


def test_quote_mismatch_gives_no_grounding_without_emitting() -> None:
    received: list[str] = []
    # 게이트는 통과(본문 있음)하나 quote 가 어느 Segment 와도 안 맞아 citation 탈락. factual 도
    # 버퍼링(#62 U5)이라 검증 실패 시 validate 가 방출하지 않아 델타가 하나도 나가지 않는다.
    result = _ask(
        hits=[_hit("c1", start=18, end=24, text=QUOTE)],
        sparse=[("c1", 2.0)],
        citations=[("c1", "원문에 없는 엉뚱한 인용")],
        emit=received.append,
    )

    assert received == []  # 검증 실패 거부 초안 미방출(전면 버퍼링)
    assert isinstance(result, AskNoGrounding)


def test_emit_none_still_returns_result() -> None:
    result = _ask(
        hits=[_hit("c1", start=18, end=24, text=QUOTE)],
        sparse=[("c1", 2.0)],
        citations=[("c1", QUOTE)],
        emit=None,
    )

    assert isinstance(result, AskSuccess)
    assert result.citations[0].anchor_sec == 18


# overview Route — router LLM(fake)이 overview 로 분류하는 질의.
OVERVIEW_QUERY = "이 영상 요약해줘"
SUMMARY_TEXT = "이 영상은 상태 관리의 핵심 패턴을 단계별로 설명한다"
SUMMARY_QUOTE = "상태 관리의 핵심 패턴"


def test_overview_anchors_citation_to_chapter_start() -> None:
    """overview 질의 → summary 검색·rerank 우회 후, citation anchor 가 Chapter 시작 시각이다."""
    received: list[str] = []
    graph = _graph(
        hits=[_summary_hit("dQw:summary:1", start=300, end=600, text=SUMMARY_TEXT)],
        sparse=[],  # overview 는 dense-only(use_sparse=False) — sparse 무시
        llm=_FakeLLM(answer=ANSWER, citations=[("dQw:summary:1", SUMMARY_QUOTE)], route="overview"),
    )
    result = ask(
        graph,
        "u1",
        VIDEO_ID,
        OVERVIEW_QUERY,
        history_store=_FakeAskHistoryStore(),
        emit=received.append,
    )

    assert received == [ANSWER]  # overview 는 검증 통과 후 통짜 1건 방출(#62 U2 버퍼링)
    assert isinstance(result, AskSuccess)
    assert result.route == "overview"
    assert result.reranker_used is False  # overview 는 rerank 를 우회 → 키 부재 → False
    assert len(result.citations) == 1
    assert result.citations[0].chunk_id == "dQw:summary:1"
    assert result.citations[0].anchor_sec == 300  # Chapter 시작(= summary start_sec), 서버 도출


def test_overview_quote_mismatch_gives_no_grounding() -> None:
    """overview 에서 quote 가 요약 텍스트에 없으면 검증 0건 → no_grounding. 이때 거부 초안은
    화면에 방출되지 않는다(#62 U2 버퍼링 — 검증 통과 전에는 델타를 흘리지 않음)."""
    received: list[str] = []
    graph = _graph(
        hits=[_summary_hit("dQw:summary:1", start=300, end=600, text=SUMMARY_TEXT)],
        sparse=[],
        llm=_FakeLLM(
            answer=ANSWER,
            citations=[("dQw:summary:1", "요약에 없는 엉뚱한 인용")],
            route="overview",
        ),
    )
    result = ask(
        graph,
        "u1",
        VIDEO_ID,
        OVERVIEW_QUERY,
        history_store=_FakeAskHistoryStore(),
        emit=received.append,
    )

    assert received == []  # 검증 실패 초안은 미방출(#62 U2 버퍼링)
    assert isinstance(result, AskNoGrounding)


# --- 검증 이관 리트머스 (validate 노드 산출 재사용, 재검증 금지 — #62 U1) ----------------


class _StubGraph:
    """준비된 state 를 그대로 돌려주는 stub — 재검증하면 결과가 뒤집히는 state 를 줘서
    ask() 가 그래프 산출(validated_citations)을 다시 검증하지 않고 읽는지 확인한다."""

    def __init__(self, state: dict[str, Any]) -> None:
        self._state = state

    def invoke(self, inputs: Any, config: Any = None) -> dict[str, Any]:
        return self._state


def test_ask_trusts_validated_citations_over_revalidation() -> None:
    # raw citation·chunk 가 비어 재검증하면 0건이 될 state — validate 노드 산출이 있으므로
    # AskSuccess 여야 한다(성공 방향 리트머스).
    state: dict[str, Any] = {
        "route": "factual",
        "retrieved_chunks": [],
        "reranker_used": True,
        "draft_answer": ANSWER,
        "citations": [],
        "validated_citations": [Citation(chunk_id="c1", quote=QUOTE, anchor_sec=18)],
    }
    result = ask(_StubGraph(state), "u1", VIDEO_ID, QUERY, history_store=_FakeAskHistoryStore())

    assert isinstance(result, AskSuccess)
    assert result.citations[0].anchor_sec == 18


def test_ask_trusts_empty_validated_citations_over_revalidation() -> None:
    # 재검증하면 통과할 raw citation·정합 chunk 가 있어도 validate 노드 산출이 0건이면
    # AskNoGrounding 이어야 한다(거부 방향 리트머스).
    chunk = RetrievedChunk(
        chunk_id="c1",
        score=1.0,
        dense_score=1.0,
        sparse_score=None,
        text=QUOTE,
        start_sec=18,
        end_sec=24,
        chapter_index=0,
        segments=(Segment(start_sec=18, end_sec=24, text=QUOTE),),
    )
    state: dict[str, Any] = {
        "route": "factual",
        "retrieved_chunks": [chunk],
        "reranker_used": True,
        "draft_answer": ANSWER,
        "citations": [RawCitation(chunk_id="c1", quote=QUOTE)],
        "validated_citations": [],
    }
    result = ask(_StubGraph(state), "u1", VIDEO_ID, QUERY, history_store=_FakeAskHistoryStore())

    assert isinstance(result, AskNoGrounding)


# --- fallback 기록 노출 (#62 U6 — state 산출을 반환·history 로 배선) ------------------


def test_fallback_success_exposes_original_route_and_flag() -> None:
    # fallback 재진입 후 factual 로 검증 통과한 state — 노출만 검증(트리거는 U3 담당).
    # _StubGraph 는 이 state 를 그대로 돌려주므로 성공 저장의 state["draft_answer"] 대괄호
    # 접근을 위해 draft_answer 를 포함한다.
    store = _FakeAskHistoryStore()
    state: dict[str, Any] = {
        "route": "factual",
        "original_route": "overview",
        "fallback_used": True,
        "retrieved_chunks": [],
        "reranker_used": True,
        "draft_answer": ANSWER,
        "citations": [],
        "validated_citations": [Citation(chunk_id="c1", quote=QUOTE, anchor_sec=18)],
    }
    result = ask(_StubGraph(state), "u1", VIDEO_ID, QUERY, history_store=store)

    assert isinstance(result, AskSuccess)
    assert result.original_route == "overview"  # 라우터 원 분류 노출
    assert result.fallback_used is True
    record = store.saved[0]
    assert record.route == "factual"  # 실제(교정) 경로
    assert record.original_route == "overview"
    assert record.fallback_used is True
    assert record.error_code is None


def test_fallback_no_grounding_persists_original_route_and_flag() -> None:
    # fallback 재진입 후에도 검증 0건 → no_grounding. route 는 교정된 factual 로 기록하고
    # original_route 가 원 분류(overview)를 보존한다("route=실제 경로" 규칙을 실패 경로에도 적용).
    store = _FakeAskHistoryStore()
    state: dict[str, Any] = {
        "route": "factual",
        "original_route": "overview",
        "fallback_used": True,
        "retrieved_chunks": [],
        "reranker_used": True,
        "draft_answer": ANSWER,
        "citations": [],
        "validated_citations": [],
    }
    result = ask(_StubGraph(state), "u1", VIDEO_ID, QUERY, history_store=store)

    assert isinstance(result, AskNoGrounding)
    record = store.saved[0]
    assert record.route == "factual"
    assert record.original_route == "overview"
    assert record.fallback_used is True
    assert record.error_code == "no_grounding"


# --- 영속화 (ask_history) ---------------------------------------------------------


def test_success_persists_history_row() -> None:
    store = _FakeAskHistoryStore()
    result = _ask(
        hits=[_hit("c1", start=18, end=24, text=QUOTE)],
        sparse=[("c1", 2.0)],
        citations=[("c1", QUOTE)],
        history_store=store,
    )

    assert isinstance(result, AskSuccess)
    assert len(store.saved) == 1
    record = store.saved[0]
    assert record.ask_id == result.ask_id  # done 프레임 ask_id 와 저장 row 가 같은 식별자
    assert record.user_id == "u1"
    assert record.video_id == VIDEO_ID
    assert record.query == QUERY
    assert record.answer == ANSWER  # state["draft_answer"] 전문
    assert record.citations is not None and record.citations[0]["chunk_id"] == "c1"
    assert record.route == "factual"
    assert record.error_code is None
    assert record.latency_ms >= 0
    assert record.original_route is None  # fallback 미발동 → 원 분류 보존값 없음
    assert record.fallback_used is False
    assert result.original_route is None  # 반환 객체에도 비fallback 기본값 노출
    assert result.fallback_used is False


def test_no_grounding_before_streaming_persists_row_without_answer() -> None:
    # 게이트 차단(근거 0건) → answer_node 미실행 → draft_answer 부재 → answer None.
    store = _FakeAskHistoryStore()
    result = _ask(hits=[], sparse=[], citations=[("c1", QUOTE)], history_store=store)

    assert isinstance(result, AskNoGrounding)
    assert len(store.saved) == 1
    record = store.saved[0]
    assert record.error_code == "no_grounding"
    assert record.citations is None
    assert record.answer is None  # 델타 전 차단이라 초안 자체가 없음
    assert record.route == "factual"


def test_no_grounding_after_answer_persists_draft_answer() -> None:
    # 사후 안전망(quote mismatch): 게이트 통과로 answer_node 가 실행돼 draft_answer 가 state 에
    # 남아 보존된다(#62 U5 버퍼링이라 화면엔 델타가 안 나가도 초안은 기록된다).
    store = _FakeAskHistoryStore()
    result = _ask(
        hits=[_hit("c1", start=18, end=24, text=QUOTE)],
        sparse=[("c1", 2.0)],
        citations=[("c1", "원문에 없는 엉뚱한 인용")],
        history_store=store,
    )

    assert isinstance(result, AskNoGrounding)
    assert len(store.saved) == 1
    record = store.saved[0]
    assert record.error_code == "no_grounding"
    assert record.citations is None
    assert record.answer == ANSWER  # 초안 보존(게이트 후 실패)


def test_infra_error_persists_error_row_and_reraises() -> None:
    store = _FakeAskHistoryStore()
    graph = build_ask_graph(
        embedder=_RaisingEmbedder(),  # retrieve 노드가 삼키지 않고 전파
        vector_store=_FakeVectorStore([]),
        sparse_index=_FakeSparseIndex([]),
        llm=_FakeLLM(answer=ANSWER, citations=[]),
        reranker=_IdentityReranker(),
    )

    with pytest.raises(EmbeddingError):  # 원 예외는 마스킹되지 않고 전파
        ask(graph, "u1", VIDEO_ID, QUERY, history_store=store)

    assert len(store.saved) == 1
    record = store.saved[0]
    assert record.error_code == "internal_error"
    assert record.answer is None
    assert record.route is None
    assert record.latency_ms >= 0


def test_save_failure_does_not_break_answer() -> None:
    # best-effort: 저장이 실패해도 이미 만들어진 답변(AskSuccess)을 깨뜨리지 않는다.
    result = _ask(
        hits=[_hit("c1", start=18, end=24, text=QUOTE)],
        sparse=[("c1", 2.0)],
        citations=[("c1", QUOTE)],
        history_store=_FailingAskHistoryStore(),
    )

    assert isinstance(result, AskSuccess)
    assert result.citations[0].anchor_sec == 18


def test_save_retries_once_and_persists_after_transient_failure() -> None:
    # best-effort 는 1회 재시도한다 — 첫 시도가 실패해도 두 번째 시도에서 실제로 저장돼야 한다.
    store = _FailOnceAskHistoryStore()
    result = _ask(
        hits=[_hit("c1", start=18, end=24, text=QUOTE)],
        sparse=[("c1", 2.0)],
        citations=[("c1", QUOTE)],
        history_store=store,
    )

    assert isinstance(result, AskSuccess)
    assert store.calls == 2  # 최초 1회 + 재시도 1회
    assert len(store.saved) == 1  # 재시도에서 최종 저장됨
    assert store.saved[0].ask_id == result.ask_id


def test_validate_for_route_logs_rescued_citation_count(caplog: pytest.LogCaptureFixture) -> None:
    """구제 발동(통과 인용의 chunk_id ≠ LLM 신고값) 시 경고 로그로 건수를 남긴다 — 조용한
    수리 금지: LLM 의 chunk_id 오기가 늘면 로그로 드러나야 한다(#66 U5b 관측 요건)."""
    chunk = RetrievedChunk(
        chunk_id="c_real:caption:0:0",
        score=1.0,
        dense_score=1.0,
        sparse_score=None,
        text=QUOTE,
        start_sec=18,
        end_sec=24,
        chapter_index=0,
        segments=(Segment(start_sec=18, end_sec=24, text=QUOTE),),
    )
    raw = [RawCitation(chunk_id="c_real", quote=QUOTE)]  # 신고 ID 는 후보에 없음(잘린 형태)

    with caplog.at_level("WARNING", logger="application.ask_service"):
        validated = validate_for_route("factual", raw, [chunk])

    assert [c.chunk_id for c in validated] == ["c_real:caption:0:0"]  # 구제 통과
    assert any("역산 구제 1건" in record.message for record in caplog.records)


def test_validate_for_route_no_rescue_log_when_chunk_id_correct(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """정상 chunk_id 경로에서는 구제 로그가 남지 않는다 (거짓 경보 방지)."""
    chunk = RetrievedChunk(
        chunk_id="c1",
        score=1.0,
        dense_score=1.0,
        sparse_score=None,
        text=QUOTE,
        start_sec=18,
        end_sec=24,
        chapter_index=0,
        segments=(Segment(start_sec=18, end_sec=24, text=QUOTE),),
    )

    with caplog.at_level("WARNING", logger="application.ask_service"):
        validated = validate_for_route(
            "factual", [RawCitation(chunk_id="c1", quote=QUOTE)], [chunk]
        )

    assert [c.chunk_id for c in validated] == ["c1"]
    assert not any("역산 구제" in record.message for record in caplog.records)

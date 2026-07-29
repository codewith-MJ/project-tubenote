"""Ask 그래프 노드 단위 테스트 — 각 노드의 state-in → state-out(부품은 fake).

검증 대상:
- router_node: 키워드(overview) / LLM fallback(factual) 경로로 route 분류
- retrieve_node: route 별 retrieve_for_route 결과를 retrieved_chunks 로 (fake 포트 주입)
- grounding_gate: route-aware 3-way(END / "rerank" / "answer")
- make_rerank_node: 후보 재정렬→top_k 매핑 / 실패·빈 후보 폴백 + reranker_used 노출
- answer_node: 델타를 흘리지 않고(#62 U5 전면 버퍼링, emit 미수신) 최종 답·날것 citations 만 state 에 기록
- answer_node 컨텍스트: factual=자막 [mm:ss]·상위 N개 / overview=Chapter 요약·cap 없음
"""

from typing import Any

from langgraph.graph import END
from pydantic import BaseModel

from application.retrieve_service import RetrievedChunk
from domain.citation import RawCitation
from domain.models import Segment
from graph.nodes import (
    ANSWER_CONTEXT_TOP_N,
    RERANK_TOP_K,
    AnswerOutput,
    grounding_gate,
    make_answer_node,
    make_rerank_node,
    make_retrieve_node,
    make_router_node,
    make_validate_node,
)
from ports.llm_client import Message
from ports.reranker import RerankError, RerankResult
from ports.vector_store import SearchHit

VIDEO_ID = "dQw4w9WgXcQ"
QUERY = "useEffect 는 언제 실행되나요?"
OVERVIEW_QUERY = "이 영상 전체 요약해줘"


# --- fakes -------------------------------------------------------------------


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
    """정해진 AnswerOutput 을 돌려주는 fake. answer_node 가 emit=None 으로 호출하므로(#62 U5 전면
    버퍼링) 스트리밍하지 않고 결과만 반환한다."""

    def __init__(self, *, answer: str, citations: list[tuple[str, str]]) -> None:
        self._answer = answer
        self._citations = citations
        self.seen_messages: list[Message] | None = None
        self.seen_temperature: float | None = None

    def complete(  # pragma: no cover
        self, messages: list[Message], schema: Any = None, *, temperature: float | None = None
    ) -> Any:
        raise AssertionError("answer_node 는 stream_structured 만 사용해야 함")

    def stream_structured(
        self,
        messages: list[Message],
        schema: type[BaseModel],
        *,
        emit: Any = None,
        text_field: str = "answer",
        temperature: float | None = None,
    ) -> BaseModel:
        self.seen_messages = messages
        self.seen_temperature = temperature
        return schema(
            answer=self._answer,
            citations=[{"chunk_id": cid, "quote": q} for cid, q in self._citations],
        )


class _FakeRouterLLM:
    """router 의 LLM 분류용. complete 가 호출되면 정해진 route 를 schema 로 돌려준다."""

    def __init__(self, route: str) -> None:
        self._route = route
        self.complete_called = False

    def complete(
        self,
        messages: list[Message],
        schema: type[BaseModel],
        *,
        temperature: float | None = None,
    ) -> BaseModel:
        self.complete_called = True
        return schema(route=self._route)

    def stream_structured(self, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover
        raise AssertionError("router_node 는 complete 만 사용해야 함")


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


def _chunk(
    chunk_id: str, *, segments: tuple[Segment, ...] | None, text: str | None
) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk_id,
        score=1.0,
        dense_score=1.0,
        sparse_score=None,
        text=text,
        start_sec=segments[0].start_sec if segments else None,
        end_sec=segments[-1].end_sec if segments else None,
        chapter_index=0,
        segments=segments,
    )


def _summary_chunk(chunk_id: str, *, start: int, end: int, text: str) -> RetrievedChunk:
    """summary chunk(segments 없음, text·Chapter 구간만 보유)."""
    return RetrievedChunk(
        chunk_id=chunk_id,
        score=1.0,
        dense_score=1.0,
        sparse_score=None,
        text=text,
        start_sec=start,
        end_sec=end,
        chapter_index=0,
        segments=None,
    )


# --- router / retrieve / gate / rerank --------------------------------------


def test_router_node_llm_classifies_overview() -> None:
    llm = _FakeRouterLLM(route="overview")
    out = make_router_node(llm)({"query": OVERVIEW_QUERY})
    assert out == {"route": "overview"}
    assert llm.complete_called is True  # 모든 질의가 LLM 분류를 거친다(#54)


def test_router_node_llm_classifies_factual() -> None:
    llm = _FakeRouterLLM(route="factual")
    out = make_router_node(llm)({"query": QUERY})
    assert out == {"route": "factual"}
    assert llm.complete_called is True


def test_retrieve_node_factual_uses_caption_and_sparse() -> None:
    sparse = _FakeSparseIndex([("c1", 2.0)])
    node = make_retrieve_node(
        _FakeEmbedder(),
        _FakeVectorStore(
            [_hit("c1", start=18, end=24, text="useEffect 는 렌더링 후에 실행됩니다")]
        ),
        sparse,
    )
    out = node({"route": "factual", "video_id": VIDEO_ID, "query": QUERY})
    chunks = out["retrieved_chunks"]
    assert [c.chunk_id for c in chunks] == ["c1"]
    assert chunks[0].text == "useEffect 는 렌더링 후에 실행됩니다"


def test_retrieve_node_overview_skips_sparse() -> None:
    class _ExplodingSparseIndex:
        def search(self, video_id: str, query: str, top_k: int) -> list[tuple[str, float]]:
            raise AssertionError("overview 는 sparse 를 호출하면 안 됨(caption 누수)")

    node = make_retrieve_node(
        _FakeEmbedder(),
        _FakeVectorStore([_hit("s0", start=0, end=60, text="요약")]),
        _ExplodingSparseIndex(),
    )
    out = node({"route": "overview", "video_id": VIDEO_ID, "query": OVERVIEW_QUERY})
    assert [c.chunk_id for c in out["retrieved_chunks"]] == ["s0"]


def test_grounding_gate_factual_routes_to_rerank() -> None:
    state = {
        "route": "factual",
        "retrieved_chunks": [_chunk("c1", segments=(Segment(0, 5, "a"),), text="a")],
    }
    assert grounding_gate(state) == "rerank"


def test_grounding_gate_overview_routes_to_answer_with_text_only() -> None:
    state = {
        "route": "overview",
        "retrieved_chunks": [_summary_chunk("s0", start=0, end=60, text="요약")],
    }
    assert grounding_gate(state) == "answer"


def test_grounding_gate_factual_rejects_segmentless_chunk() -> None:
    state = {"route": "factual", "retrieved_chunks": [_chunk("c1", segments=None, text="요약")]}
    assert grounding_gate(state) == END


def test_grounding_gate_ends_when_no_payload() -> None:
    state = {"route": "overview", "retrieved_chunks": [_chunk("c9", segments=None, text=None)]}
    assert grounding_gate(state) == END


class _SpyReranker:
    """rerank 호출을 기록하고 identity 상위 top_k 를 돌려주는 가짜 reranker(error 모드 지원)."""

    def __init__(self, *, error: bool = False) -> None:
        self.calls: list[tuple[str, list[str], int]] = []
        self._error = error

    def rerank(self, query: str, documents: list[str], top_k: int) -> list[RerankResult]:
        self.calls.append((query, list(documents), top_k))
        if self._error:
            raise RerankError("재정렬 추론 실패")
        # 입력 순서 그대로 점수만 내림차순으로 부여해 상위 top_k 절단(매핑 검증용).
        ranked = [
            RerankResult(index=i, score=float(len(documents) - i)) for i in range(len(documents))
        ]
        return ranked[:top_k]


def _factual_chunks(n: int) -> list[RetrievedChunk]:
    return [
        _chunk(f"c{i}", segments=(Segment(i, i + 1, f"문장{i}"),), text=f"문장{i}")
        for i in range(n)
    ]


def test_rerank_node_truncates_to_top_k_and_maps_indices() -> None:
    reranker = _SpyReranker()
    retrieved = _factual_chunks(RERANK_TOP_K + 3)  # >top_k 입력
    out = make_rerank_node(reranker)({"query": QUERY, "retrieved_chunks": retrieved})

    reranked = out["reranked_chunks"]
    assert [c.chunk_id for c in reranked] == [f"c{i}" for i in range(RERANK_TOP_K)]  # 상위 5개 매핑
    assert out["reranker_used"] is True
    query, documents, top_k = reranker.calls[0]
    assert query == QUERY
    assert top_k == RERANK_TOP_K
    assert documents == [f"문장{i}" for i in range(RERANK_TOP_K + 3)]  # 후보 text 그대로 전달


def test_rerank_node_falls_back_to_retrieved_on_error() -> None:
    reranker = _SpyReranker(error=True)
    retrieved = _factual_chunks(3)
    out = make_rerank_node(reranker)({"query": QUERY, "retrieved_chunks": retrieved})

    assert out["reranked_chunks"] is retrieved  # 폴백 = retrieve 결과 그대로
    assert out["reranker_used"] is False


def test_rerank_node_skips_reranker_when_no_text_candidates() -> None:
    reranker = _SpyReranker()
    retrieved = [_chunk("c1", segments=None, text=None)]  # sparse-only(인용 불가)
    out = make_rerank_node(reranker)({"query": QUERY, "retrieved_chunks": retrieved})

    assert out["reranked_chunks"] is retrieved
    assert out["reranker_used"] is False
    assert reranker.calls == []  # 후보가 없으면 reranker 미호출


def test_rerank_node_maps_indices_to_text_candidates_only() -> None:
    """sparse-only(text None)가 섞여 있어도 후보(text 보유)만 추려 재정렬하고, reranker index 는
    retrieved 가 아니라 candidates 기준으로 매핑된다(역순 결과로 매핑 정확성을 드러낸다)."""

    class _ReorderReranker:
        def __init__(self) -> None:
            self.seen_documents: list[str] | None = None

        def rerank(self, query: str, documents: list[str], top_k: int) -> list[RerankResult]:
            self.seen_documents = list(documents)
            # 입력을 역순으로 재정렬해 반환 → index 가 candidates 기준임을 검증할 수 있다.
            return [RerankResult(index=i, score=float(i)) for i in reversed(range(len(documents)))]

    reranker = _ReorderReranker()
    retrieved = [
        _chunk("dense_a", segments=(Segment(0, 1, "에이"),), text="에이"),
        _chunk("sparse_b", segments=None, text=None),  # 인용 불가 → 후보 제외
        _chunk("dense_c", segments=(Segment(2, 3, "씨"),), text="씨"),
        _chunk("sparse_d", segments=None, text=None),  # 인용 불가 → 후보 제외
    ]
    out = make_rerank_node(reranker)({"query": QUERY, "retrieved_chunks": retrieved})

    assert reranker.seen_documents == ["에이", "씨"]  # 후보 text 만, retrieved 순서대로
    assert [c.chunk_id for c in out["reranked_chunks"]] == ["dense_c", "dense_a"]  # 역순 매핑
    assert out["reranker_used"] is True


# --- answer ------------------------------------------------------------------


def test_answer_node_records_draft_and_citations() -> None:
    """answer 노드는 초안·날것 citations 만 state 에 기록한다. #62 U5 전면 버퍼링으로 emit(config)
    을 아예 받지 않아 델타를 흘릴 수단이 없다(스트리밍 불가의 구조적 보장) — 방출은 검증 통과 후
    validate 가 맡는다. answer 단계 무방출은 test_ask_graph_runs_factual_path_end_to_end(통짜 1건)
    로 e2e 확인한다."""
    llm = _FakeLLM(
        answer="useEffect 는 렌더링 후에 실행됩니다 [00:18]",
        citations=[("c1", "useEffect 는 렌더링 후에 실행됩니다")],
    )
    seg = Segment(start_sec=18, end_sec=24, text="useEffect 는 렌더링 후에 실행됩니다")
    state = {
        "query": QUERY,
        "route": "factual",
        "reranked_chunks": [_chunk("c1", segments=(seg,), text=seg.text)],
    }

    out = make_answer_node(llm)(state)

    assert out["draft_answer"] == "useEffect 는 렌더링 후에 실행됩니다 [00:18]"
    assert out["citations"] == [
        RawCitation(chunk_id="c1", quote="useEffect 는 렌더링 후에 실행됩니다")
    ]


def test_answer_node_passes_temperature_to_llm() -> None:
    """make_answer_node 에 준 temperature 가 stream_structured 호출까지 전달된다(U6 실험 배선)."""
    llm = _FakeLLM(answer="x", citations=[])
    seg = Segment(start_sec=0, end_sec=1, text="본문")
    state = {
        "query": QUERY,
        "route": "factual",
        "reranked_chunks": [_chunk("c1", segments=(seg,), text=seg.text)],
    }

    make_answer_node(llm, temperature=0.2)(state)

    assert llm.seen_temperature == 0.2


def test_answer_node_overview_records_draft_and_citations() -> None:
    """overview 도 초안·citations 만 기록한다(route별 컨텍스트만 다를 뿐 기록 책임은 동일)."""
    llm = _FakeLLM(answer="요약 답변", citations=[("s0", "핵심 요약")])
    summary = _summary_chunk("s0", start=0, end=90, text="핵심 요약")
    state = {"query": OVERVIEW_QUERY, "route": "overview", "retrieved_chunks": [summary]}

    out = make_answer_node(llm)(state)

    assert out["draft_answer"] == "요약 답변"
    assert out["citations"] == [RawCitation(chunk_id="s0", quote="핵심 요약")]


def test_answer_node_context_formats_mmss_and_excludes_sparse_only() -> None:
    llm = _FakeLLM(answer="x", citations=[])
    payload = _chunk(
        "c1",
        segments=(Segment(start_sec=78, end_sec=84, text="의존성 배열이 비어 있으면"),),
        text="의존성 배열이 비어 있으면",
    )
    sparse_only = _chunk("c2", segments=None, text=None)
    state = {"query": QUERY, "route": "factual", "reranked_chunks": [payload, sparse_only]}

    make_answer_node(llm)(state)

    user_message = llm.seen_messages[-1].content
    assert "[01:18] 의존성 배열이 비어 있으면" in user_message  # 78초 → 01:18 (표시=anchor)
    assert "c1" in user_message
    assert "c2" not in user_message  # sparse-only(payload None)는 인용 불가라 컨텍스트 제외


def test_answer_node_context_caps_at_top_n() -> None:
    llm = _FakeLLM(answer="x", citations=[])
    chunks = [
        _chunk(
            f"c{i}",
            segments=(Segment(start_sec=i, end_sec=i + 1, text=f"문장{i}"),),
            text=f"문장{i}",
        )
        for i in range(ANSWER_CONTEXT_TOP_N + 3)
    ]
    state = {"query": QUERY, "route": "factual", "reranked_chunks": chunks}

    make_answer_node(llm)(state)

    user_message = llm.seen_messages[-1].content
    assert "c0" in user_message
    assert f"c{ANSWER_CONTEXT_TOP_N - 1}" in user_message
    assert f"c{ANSWER_CONTEXT_TOP_N}" not in user_message  # N개 초과분은 제외


def test_answer_node_overview_formats_chapter_summaries() -> None:
    """overview: segments 없는 summary chunk 를 Chapter 구간+요약 텍스트로 포맷하고, rerank 를
    우회해 reranked_chunks 가 없을 때 retrieved_chunks 로 폴백한다."""
    llm = _FakeLLM(answer="x", citations=[])
    summaries = [
        _summary_chunk("s0", start=0, end=90, text="도입부에서 주제를 소개한다"),
        _summary_chunk("s1", start=90, end=300, text="핵심 논점 세 가지를 설명한다"),
    ]
    state = {"query": OVERVIEW_QUERY, "route": "overview", "retrieved_chunks": summaries}

    make_answer_node(llm)(state)

    user_message = llm.seen_messages[-1].content
    assert "Chapter별 요약" in user_message
    assert "[청크 s0] [00:00-01:30]" in user_message
    assert "도입부에서 주제를 소개한다" in user_message
    assert "[청크 s1] [01:30-05:00]" in user_message
    # overview 시스템 프롬프트(요약 근거)로 분기
    assert "Chapter별 요약을 근거로" in llm.seen_messages[0].content


def test_answer_node_overview_has_no_context_cap() -> None:
    """overview 는 ANSWER_CONTEXT_TOP_N cap 없이 검색된 전부를 컨텍스트로 준다."""
    llm = _FakeLLM(answer="x", citations=[])
    summaries = [
        _summary_chunk(f"s{i}", start=i * 60, end=(i + 1) * 60, text=f"요약{i}")
        for i in range(ANSWER_CONTEXT_TOP_N + 3)
    ]
    state = {"query": OVERVIEW_QUERY, "route": "overview", "retrieved_chunks": summaries}

    make_answer_node(llm)(state)

    user_message = llm.seen_messages[-1].content
    assert f"[청크 s{ANSWER_CONTEXT_TOP_N + 2}]" in user_message  # cap 초과분도 포함


# --- validate ----------------------------------------------------------------


def test_validate_node_overview_emits_answer_after_grounding() -> None:
    """overview 는 검증 통과 시 validate 노드가 draft_answer 를 통짜 1건으로 방출한다(버퍼링
    해소 지점). answer 단계가 억눌러 둔 답을 검증이라는 유일한 앎의 지점에서 내보낸다."""
    summary = _summary_chunk("s0", start=0, end=90, text="핵심 요약 텍스트")
    state = {
        "route": "overview",
        "citations": [RawCitation(chunk_id="s0", quote="핵심 요약")],
        "draft_answer": "이 영상은 세 가지 핵심을 다룹니다",
        "retrieved_chunks": [summary],
    }

    received: list[str] = []
    out = make_validate_node()(state, {"configurable": {"emit": received.append}})

    assert received == ["이 영상은 세 가지 핵심을 다룹니다"]  # 통짜 1건
    assert [c.chunk_id for c in out["validated_citations"]] == ["s0"]


def test_validate_node_overview_suppresses_emit_when_grounding_fails() -> None:
    """overview 검증 0건이면 거부 초안을 방출하지 않는다(#62 U2 완료 기준 — 거짓 거부 비노출)."""
    summary = _summary_chunk("s0", start=0, end=90, text="핵심 요약 텍스트")
    state = {
        "route": "overview",
        "citations": [RawCitation(chunk_id="s0", quote="요약에 없는 엉뚱한 인용")],
        "draft_answer": "이 영상에는 그 내용이 없습니다",
        "retrieved_chunks": [summary],
    }

    received: list[str] = []
    out = make_validate_node()(state, {"configurable": {"emit": received.append}})

    assert received == []  # 검증 실패 초안 미방출
    assert out["validated_citations"] == []


def test_validate_node_factual_emits_answer_after_grounding() -> None:
    """factual 도 answer 단계에서 버퍼링되므로(#62 U5), 검증 통과 시 validate 가 draft_answer 를
    통짜 1건으로 방출한다(overview 와 동일 경로 — route 무관)."""
    seg = Segment(start_sec=18, end_sec=24, text="렌더링 후에 실행됩니다")
    state = {
        "route": "factual",
        "citations": [RawCitation(chunk_id="c1", quote="렌더링 후에 실행됩니다")],
        "draft_answer": "useEffect 는 렌더링 후에 실행됩니다",
        "reranked_chunks": [_chunk("c1", segments=(seg,), text="렌더링 후에 실행됩니다")],
    }

    received: list[str] = []
    out = make_validate_node()(state, {"configurable": {"emit": received.append}})

    assert received == ["useEffect 는 렌더링 후에 실행됩니다"]  # 검증 통과 후 통짜 1건
    assert [c.chunk_id for c in out["validated_citations"]] == ["c1"]


def test_validate_node_rescues_wrong_chunk_id_and_emits() -> None:
    """LLM 이 chunk_id 에 영상 ID 만 적어도(U5 실측 회귀 재현) quote 가 컨텍스트 청크에
    verbatim 실존하면 validate 가 실제 청크로 구제해 방출한다(#66 U5b)."""
    seg = Segment(start_sec=18, end_sec=24, text="렌더링 후에 실행됩니다")
    state = {
        "route": "factual",
        "citations": [RawCitation(chunk_id="dQw4w9WgXcQ", quote="렌더링 후에 실행됩니다")],
        "draft_answer": "useEffect 는 렌더링 후에 실행됩니다",
        "reranked_chunks": [
            _chunk("dQw4w9WgXcQ:caption:0:0", segments=(seg,), text="렌더링 후에 실행됩니다")
        ],
    }

    received: list[str] = []
    out = make_validate_node()(state, {"configurable": {"emit": received.append}})

    assert received == ["useEffect 는 렌더링 후에 실행됩니다"]  # 구제 통과 후 통짜 1건
    assert [c.chunk_id for c in out["validated_citations"]] == ["dQw4w9WgXcQ:caption:0:0"]
    assert out["validated_citations"][0].anchor_sec == 18


def test_validate_node_overview_without_emit_still_validates() -> None:
    """emit 미주입(eval·비스트리밍) 경로에서도 검증은 정상 수행되고 방출만 생략된다."""
    summary = _summary_chunk("s0", start=0, end=90, text="핵심 요약 텍스트")
    state = {
        "route": "overview",
        "citations": [RawCitation(chunk_id="s0", quote="핵심 요약")],
        "draft_answer": "이 영상은 세 가지 핵심을 다룹니다",
        "retrieved_chunks": [summary],
    }

    out = make_validate_node()(state, {})

    assert [c.chunk_id for c in out["validated_citations"]] == ["s0"]


def test_answer_output_schema_citation_has_no_anchor() -> None:
    # 출력 schema 의 citation 은 {chunk_id, quote} 만 — anchor_sec 는 서버(U2) 도출
    fields = set(AnswerOutput.model_fields["citations"].annotation.__args__[0].model_fields)
    assert fields == {"chunk_id", "quote"}

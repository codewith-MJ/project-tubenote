"""Ask 그래프 배선 테스트 — START→Router→Retrieve→[게이트]→(Rerank)→Answer→END 통합(부품 fake).

컴파일된 그래프를 invoke 해, 노드들이 엣지 순서대로 전이하며 state 를 채우는지 검증한다.
emit 은 요청별 런타임 값이므로 config={"configurable":{"emit":...}} 로 주입한다.
"""

from typing import Any

from pydantic import BaseModel

from domain.models import Segment
from graph.build import build_ask_graph, build_routing_graph
from ports.llm_client import Message
from ports.reranker import RerankResult
from ports.vector_store import SearchHit

VIDEO_ID = "dQw4w9WgXcQ"
QUERY = "useEffect 는 언제 실행되나요?"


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
        self.seen_temperature: float | None = None

    def complete(
        self, messages: list[Message], schema: Any = None, *, temperature: float | None = None
    ) -> Any:
        # router 의 LLM 분류용. answer 노드는 stream_structured 만 사용.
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
        self.seen_temperature = temperature
        return schema(
            answer=self._answer,
            citations=[{"chunk_id": cid, "quote": q} for cid, q in self._citations],
        )


class _SpyReranker:
    """rerank 호출 횟수를 기록하고 identity 상위 top_k 를 돌려주는 가짜 reranker."""

    def __init__(self) -> None:
        self.calls = 0

    def rerank(self, query: str, documents: list[str], top_k: int) -> list[RerankResult]:
        self.calls += 1
        ranked = [
            RerankResult(index=i, score=float(len(documents) - i)) for i in range(len(documents))
        ]
        return ranked[:top_k]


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


def test_ask_graph_runs_factual_path_end_to_end() -> None:
    answer = "useEffect 는 렌더링 후에 실행됩니다 [00:18]"
    reranker = _SpyReranker()
    graph = build_ask_graph(
        embedder=_FakeEmbedder(),
        vector_store=_FakeVectorStore(
            [_hit("c1", start=18, end=24, text="useEffect 는 렌더링 후에 실행됩니다")]
        ),
        sparse_index=_FakeSparseIndex([("c1", 2.0)]),
        llm=_FakeLLM(answer=answer, citations=[("c1", "useEffect 는 렌더링 후에 실행됩니다")]),
        reranker=reranker,
    )

    received: list[str] = []
    final = graph.invoke(
        {"query": QUERY, "user_id": "u1", "video_id": VIDEO_ID},
        config={"configurable": {"emit": received.append}},
    )

    assert final["route"] == "factual"
    assert [c.chunk_id for c in final["retrieved_chunks"]] == ["c1"]
    assert [c.chunk_id for c in final["reranked_chunks"]] == ["c1"]
    assert final["reranker_used"] is True
    assert reranker.calls == 1  # factual 은 rerank 노드를 1회 거친다
    assert final["draft_answer"] == answer
    assert [c.chunk_id for c in final["citations"]] == ["c1"]
    # validate 노드가 그래프 안에서 검증을 마쳐 anchor 는 픽스처 segment 의 start_sec 로 도출된다.
    assert [(c.chunk_id, c.anchor_sec) for c in final["validated_citations"]] == [("c1", 18)]
    # factual 도 검증 통과 후 validate 노드가 통짜 1건으로 방출한다(#62 U5 전면 버퍼링).
    assert received == [answer]


def test_ask_graph_passes_answer_temperature_to_llm() -> None:
    """build_ask_graph(answer_temperature=...) 가 answer 노드를 거쳐 LLM 호출까지 도달한다(U6 실험 배선)."""
    llm = _FakeLLM(answer="X [00:18]", citations=[("c1", "X")])
    graph = build_ask_graph(
        embedder=_FakeEmbedder(),
        vector_store=_FakeVectorStore([_hit("c1", start=18, end=24, text="X")]),
        sparse_index=_FakeSparseIndex([("c1", 2.0)]),
        llm=llm,
        reranker=_SpyReranker(),
        answer_temperature=0.2,
    )

    graph.invoke({"query": QUERY, "user_id": "u1", "video_id": VIDEO_ID})

    assert llm.seen_temperature == 0.2


def _build(*, hits: list[SearchHit], sparse: list[tuple[str, float]], reranker: Any = None) -> Any:
    return build_ask_graph(
        embedder=_FakeEmbedder(),
        vector_store=_FakeVectorStore(hits),
        sparse_index=_FakeSparseIndex(sparse),
        llm=_FakeLLM(answer="X", citations=[("c1", "X")]),
        reranker=reranker or _SpyReranker(),
    )


def test_search_gate_skips_answer_when_no_results() -> None:
    """검색 0건 → 게이트가 END 로 보내 answer 미실행(emit 미호출, 산출 키 없음)."""
    graph = _build(hits=[], sparse=[])

    received: list[str] = []
    final = graph.invoke(
        {"query": QUERY, "user_id": "u1", "video_id": VIDEO_ID},
        config={"configurable": {"emit": received.append}},
    )

    assert received == []
    assert "draft_answer" not in final
    assert "citations" not in final
    assert "validated_citations" not in final  # 게이트 END → validate 노드 미경유


def test_search_gate_skips_answer_when_only_sparse_only_chunk() -> None:
    """본문 없는 sparse-only chunk 만 잡히면 인용 불가 → 게이트가 answer 를 건너뛴다."""
    graph = _build(hits=[], sparse=[("c9", 1.0)])  # dense 미등장 → payload(text/segments)=None

    received: list[str] = []
    final = graph.invoke(
        {"query": QUERY, "user_id": "u1", "video_id": VIDEO_ID},
        config={"configurable": {"emit": received.append}},
    )

    assert [c.chunk_id for c in final["retrieved_chunks"]] == ["c9"]
    assert received == []
    assert "draft_answer" not in final
    assert "citations" not in final
    assert "validated_citations" not in final  # 게이트 END → validate 노드 미경유


def _summary_hit(chunk_id: str, *, start: int, end: int, text: str) -> SearchHit:
    """summary SearchHit(segments 없음, source=summary)."""
    return SearchHit(
        chunk_id=chunk_id,
        video_id=VIDEO_ID,
        chapter_index=0,
        start_sec=start,
        end_sec=end,
        text=text,
        source="summary",
        segments=None,
        score=1.0,
    )


def test_ask_graph_runs_overview_path_bypassing_rerank() -> None:
    """overview 질의는 summary 를 검색하고 rerank 를 우회해 곧장 answer 로 간다."""
    answer = "이 영상은 세 가지 핵심을 다룬다"
    reranker = _SpyReranker()
    graph = build_ask_graph(
        embedder=_FakeEmbedder(),
        vector_store=_FakeVectorStore([_summary_hit("s0", start=0, end=90, text="핵심 요약")]),
        sparse_index=_FakeSparseIndex([]),
        llm=_FakeLLM(answer=answer, citations=[("s0", "핵심 요약")], route="overview"),
        reranker=reranker,
    )

    received: list[str] = []
    final = graph.invoke(
        {"query": "이 영상 요약해줘", "user_id": "u1", "video_id": VIDEO_ID},
        config={"configurable": {"emit": received.append}},
    )

    assert final["route"] == "overview"
    assert [c.chunk_id for c in final["retrieved_chunks"]] == ["s0"]
    assert "reranked_chunks" not in final  # rerank 노드 미경유
    assert "reranker_used" not in final  # 우회 → 노드가 키를 채우지 않음
    assert reranker.calls == 0  # overview 는 rerank 를 우회한다
    assert final["draft_answer"] == answer
    # overview anchor 는 픽스처 summary hit 의 start_sec (Chapter 시작).
    assert [(c.chunk_id, c.anchor_sec) for c in final["validated_citations"]] == [("s0", 0)]
    # overview 는 검증 통과 후 validate 노드가 통짜 1건으로 방출한다(#62 U2 — answer 단계 미방출).
    assert received == [answer]


def test_ask_graph_overview_rejected_answer_is_never_emitted() -> None:
    """overview 답변이 인용 검증 0건이면 어떤 델타도 흘리지 않는다(#62 U2 완료 기준).

    거부 초안은 state(draft_answer)에만 남고 화면에는 나가지 않는다 — U3 fallback 이 이 미방출
    초안을 factual 재검색으로 대체할 여지를 남긴다."""
    reranker = _SpyReranker()
    graph = build_ask_graph(
        embedder=_FakeEmbedder(),
        vector_store=_FakeVectorStore([_summary_hit("s0", start=0, end=90, text="핵심 요약")]),
        sparse_index=_FakeSparseIndex([]),
        # quote 가 요약 텍스트에 없어 검증이 0건으로 떨어진다.
        llm=_FakeLLM(
            answer="이 영상에는 그 내용이 없습니다",
            citations=[("s0", "요약에 없는 엉뚱한 인용")],
            route="overview",
        ),
        reranker=reranker,
    )

    received: list[str] = []
    final = graph.invoke(
        {"query": "이 영상 요약해줘", "user_id": "u1", "video_id": VIDEO_ID},
        config={"configurable": {"emit": received.append}},
    )

    assert received == []  # 거부 답변 비노출
    assert final["validated_citations"] == []  # 검증 0건
    assert final["draft_answer"] == "이 영상에는 그 내용이 없습니다"  # 초안은 state 에 잔존


class _SourceAwareVectorStore:
    """source 별로 다른 hit 을 돌려주는 가짜 벡터스토어 (#62 U3 fallback 재진입 검증용).

    실제 Qdrant 단일 collection + source payload 필드(ADR 0003)를 흉내낸다. overview 1차는
    summary(source=summary)를, fallback 으로 route 가 factual 로 교정된 2차는 caption
    (source=caption)을 검색하므로, 재진입 전후 검색 결과가 달라지는 것을 재현한다."""

    def __init__(self, *, summary: list[SearchHit], caption: list[SearchHit]) -> None:
        self._by_source = {"summary": summary, "caption": caption}

    def search(
        self, query_vector: Any, *, video_id: str, source: str, top_k: int
    ) -> list[SearchHit]:
        return self._by_source.get(source, [])


def test_ask_graph_falls_back_to_factual_when_overview_ungrounded() -> None:
    """overview 답변이 인용 검증 0건이면 factual 로 route 교정 후 caption 을 재검색해 답한다.

    라우터 원 분류(overview)는 original_route 로 보존하고, 실제 답변 경로는 factual 로 바뀐다.
    1차 overview 초안·2차 factual 답변 모두 버퍼링(#62 U5)돼, 2차 검증 통과 후 통짜 1건만 흐른다
    (번복 없음 — 1차 거부 초안도 2차 생성 중 델타도 화면에 나가지 않는다)."""
    answer = "useEffect 는 렌더링 후에 실행됩니다"
    reranker = _SpyReranker()
    graph = build_ask_graph(
        embedder=_FakeEmbedder(),
        vector_store=_SourceAwareVectorStore(
            summary=[_summary_hit("s0", start=0, end=90, text="이 영상의 개요 요약")],
            caption=[_hit("c1", start=18, end=24, text="useEffect 는 렌더링 후에 실행됩니다")],
        ),
        sparse_index=_FakeSparseIndex([("c1", 2.0)]),
        # citation chunk_id=c1 은 overview 1차 후보(s0)에 없어 검증 0건 → fallback.
        # 2차 factual 은 caption c1 의 자막 매칭으로 통과한다.
        llm=_FakeLLM(
            answer=answer,
            citations=[("c1", "useEffect 는 렌더링 후에 실행됩니다")],
            route="overview",
        ),
        reranker=reranker,
    )

    received: list[str] = []
    final = graph.invoke(
        {"query": "useEffect 언제 실행돼?", "user_id": "u1", "video_id": VIDEO_ID},
        config={"configurable": {"emit": received.append}},
    )

    assert final["route"] == "factual"  # route 교정
    assert final["original_route"] == "overview"  # 라우터 원 분류 보존
    assert final["fallback_used"] is True
    # 2차 factual 검증 통과 — 자막 segment 매칭으로 anchor 도출.
    assert [(c.chunk_id, c.anchor_sec) for c in final["validated_citations"]] == [("c1", 18)]
    # 재진입 state replace: retrieved_chunks 가 caption(2차)으로 교체된다.
    assert [c.chunk_id for c in final["retrieved_chunks"]] == ["c1"]
    # 2차 factual 도 버퍼링돼 검증 통과 후 validate 가 통짜 1건 방출. 1차 거부 초안·2차 생성
    # 델타는 화면에 나가지 않는다(#62 U5 — 번복 없음).
    assert received == [answer]


def test_ask_graph_fallback_does_not_loop_when_factual_also_ungrounded() -> None:
    """fallback 후 2차 factual 도 검증 0건이면 래치가 재발동을 막고 그래프가 정상 종료한다."""
    reranker = _SpyReranker()
    graph = build_ask_graph(
        embedder=_FakeEmbedder(),
        vector_store=_SourceAwareVectorStore(
            summary=[_summary_hit("s0", start=0, end=90, text="개요 요약")],
            caption=[_hit("c1", start=18, end=24, text="실제 자막 내용")],
        ),
        sparse_index=_FakeSparseIndex([("c1", 2.0)]),
        # quote 가 어느 소스 텍스트에도 없어 1차·2차 모두 검증 0건.
        llm=_FakeLLM(
            answer="이 영상에는 그 내용이 없습니다",
            citations=[("c1", "어디에도 없는 엉뚱한 인용")],
            route="overview",
        ),
        reranker=reranker,
    )

    final = graph.invoke(
        {"query": "질문", "user_id": "u1", "video_id": VIDEO_ID},
        config={"configurable": {"emit": [].append}},
    )

    assert final["fallback_used"] is True  # 발동은 하되
    assert final["route"] == "factual"  # route 교정 후
    assert final["validated_citations"] == []  # 2차도 0건
    assert reranker.calls == 1  # factual 경로는 정확히 1회만(재진입 루프 아님)


def test_ask_graph_factual_ungrounded_does_not_fall_back() -> None:
    """factual 이 검색·답변은 했으나 검증 0건이면 fallback 하지 않고 END(단방향 overview→factual)."""
    reranker = _SpyReranker()
    graph = build_ask_graph(
        embedder=_FakeEmbedder(),
        vector_store=_SourceAwareVectorStore(
            summary=[],
            caption=[_hit("c1", start=18, end=24, text="실제 자막 내용")],
        ),
        sparse_index=_FakeSparseIndex([("c1", 2.0)]),
        llm=_FakeLLM(
            answer="답",
            citations=[("c1", "자막에 없는 엉뚱한 인용")],  # factual 검증 0건
            route="factual",
        ),
        reranker=reranker,
    )

    final = graph.invoke(
        {"query": "질문", "user_id": "u1", "video_id": VIDEO_ID},
        config={"configurable": {"emit": [].append}},
    )

    assert final["route"] == "factual"
    assert final["validated_citations"] == []
    assert "fallback_used" not in final  # 미발동
    assert "original_route" not in final
    assert reranker.calls == 1  # factual 경로 1회, 재진입 없음


def test_routing_graph_runs_router_only() -> None:
    """라우터 전용 그래프(#48 Routing Eval)는 router 만 돌아 route 를 채우고 검색은 미실행."""
    graph = build_routing_graph(_FakeLLM(answer="X", citations=[("c1", "X")], route="overview"))

    final = graph.invoke(
        {"query": "이 영상 요약해줘", "user_id": "u1", "video_id": VIDEO_ID},
        config={"configurable": {"emit": None}},
    )

    assert final["route"] == "overview"  # LLM 분류 결과
    assert "retrieved_chunks" not in final  # retrieve 노드 미경유
    assert "draft_answer" not in final  # answer 노드 미경유

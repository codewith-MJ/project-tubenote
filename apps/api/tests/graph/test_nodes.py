"""Ask 그래프 노드 단위 테스트 — 각 노드의 state-in → state-out(부품은 fake).

검증 대상:
- router_node: 질의 → route="factual" (Phase 1 최소 분류)
- retrieve_node: hybrid_retrieve 결과를 retrieved_chunks 로 (fake 포트 주입)
- rerank_node: no-op 통과 (reranked_chunks == retrieved_chunks)
- answer_node: LLM 델타를 emit 으로 순서대로 흘리고, 최종 답·날것 citations 를 state 에 기록
- answer_node 컨텍스트: payload 보유분만·상위 N개·[mm:ss] 포맷(서버 anchor 와 표시 일치)
"""

from typing import Any

from pydantic import BaseModel

from application.retrieve_service import RetrievedChunk
from domain.citation import RawCitation
from domain.models import Segment
from graph.nodes import (
    ANSWER_CONTEXT_TOP_N,
    AnswerOutput,
    make_answer_node,
    make_retrieve_node,
    rerank_node,
    router_node,
)
from ports.llm_client import Message
from ports.vector_store import SearchHit

VIDEO_ID = "dQw4w9WgXcQ"
QUERY = "useEffect 는 언제 실행되나요?"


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
    """stream_structured 로 answer 를 델타로 흘리고 정해진 AnswerOutput 을 돌려주는 fake."""

    def __init__(self, *, answer: str, citations: list[tuple[str, str]]) -> None:
        self._answer = answer
        self._citations = citations
        self.seen_messages: list[Message] | None = None

    def complete(self, messages: list[Message], schema: Any = None) -> Any:  # pragma: no cover
        raise AssertionError("answer_node 는 stream_structured 만 사용해야 함")

    def stream_structured(
        self,
        messages: list[Message],
        schema: type[BaseModel],
        *,
        emit: Any = None,
        text_field: str = "answer",
    ) -> BaseModel:
        self.seen_messages = messages
        if emit is not None:
            for i in range(0, len(self._answer), 3):
                emit(self._answer[i : i + 3])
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


# --- router / retrieve / rerank ---------------------------------------------


def test_router_node_returns_factual() -> None:
    assert router_node({"query": QUERY}) == {"route": "factual"}


def test_retrieve_node_returns_retrieved_chunks() -> None:
    node = make_retrieve_node(
        _FakeEmbedder(),
        _FakeVectorStore(
            [_hit("c1", start=18, end=24, text="useEffect 는 렌더링 후에 실행됩니다")]
        ),
        _FakeSparseIndex([("c1", 2.0)]),
    )
    out = node({"video_id": VIDEO_ID, "query": QUERY})
    chunks = out["retrieved_chunks"]
    assert [c.chunk_id for c in chunks] == ["c1"]
    assert chunks[0].text == "useEffect 는 렌더링 후에 실행됩니다"


def test_rerank_node_is_passthrough() -> None:
    retrieved = [_chunk("c1", segments=(Segment(0, 5, "a"),), text="a")]
    out = rerank_node({"retrieved_chunks": retrieved})
    assert out["reranked_chunks"] is retrieved


# --- answer ------------------------------------------------------------------


def test_answer_node_emits_deltas_and_records_state() -> None:
    llm = _FakeLLM(
        answer="useEffect 는 렌더링 후에 실행됩니다 [00:18]",
        citations=[("c1", "useEffect 는 렌더링 후에 실행됩니다")],
    )
    seg = Segment(start_sec=18, end_sec=24, text="useEffect 는 렌더링 후에 실행됩니다")
    state = {"query": QUERY, "reranked_chunks": [_chunk("c1", segments=(seg,), text=seg.text)]}

    received: list[str] = []
    out = make_answer_node(llm)(state, {"configurable": {"emit": received.append}})

    assert "".join(received) == "useEffect 는 렌더링 후에 실행됩니다 [00:18]"
    assert out["draft_answer"] == "useEffect 는 렌더링 후에 실행됩니다 [00:18]"
    assert out["citations"] == [
        RawCitation(chunk_id="c1", quote="useEffect 는 렌더링 후에 실행됩니다")
    ]


def test_answer_node_without_emit_records_state_only() -> None:
    llm = _FakeLLM(answer="답변", citations=[("c1", "근거 문장")])
    seg = Segment(start_sec=0, end_sec=5, text="근거 문장")
    state = {"query": QUERY, "reranked_chunks": [_chunk("c1", segments=(seg,), text="근거 문장")]}

    out = make_answer_node(llm)(state, {})

    assert out["draft_answer"] == "답변"
    assert out["citations"] == [RawCitation(chunk_id="c1", quote="근거 문장")]


def test_answer_node_context_formats_mmss_and_excludes_sparse_only() -> None:
    llm = _FakeLLM(answer="x", citations=[])
    payload = _chunk(
        "c1",
        segments=(Segment(start_sec=78, end_sec=84, text="의존성 배열이 비어 있으면"),),
        text="의존성 배열이 비어 있으면",
    )
    sparse_only = _chunk("c2", segments=None, text=None)
    state = {"query": QUERY, "reranked_chunks": [payload, sparse_only]}

    make_answer_node(llm)(state, {})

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
    state = {"query": QUERY, "reranked_chunks": chunks}

    make_answer_node(llm)(state, {})

    user_message = llm.seen_messages[-1].content
    assert "c0" in user_message
    assert f"c{ANSWER_CONTEXT_TOP_N - 1}" in user_message
    assert f"c{ANSWER_CONTEXT_TOP_N}" not in user_message  # N개 초과분은 제외


def test_answer_output_schema_citation_has_no_anchor() -> None:
    # 출력 schema 의 citation 은 {chunk_id, quote} 만 — anchor_sec 는 서버(U2) 도출
    fields = set(AnswerOutput.model_fields["citations"].annotation.__args__[0].model_fields)
    assert fields == {"chunk_id", "quote"}

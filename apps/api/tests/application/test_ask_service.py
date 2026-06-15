"""AskService 테스트 — fake 포트로 실제 build_ask_graph 를 통과시켜 정책을 검증한다.

검증 대상(U6 정책):
- 검색 게이트: 인용 가능한 근거 0건이면 토큰 한 개도 흘리기 전(emit 미호출) no_grounding.
- 사후 안전망: 게이트는 통과했지만(델타는 흘렀지만) 유효 citation 0건이면 no_grounding.
- 정상: 델타 누적 == 답 전체, anchor 는 매칭 Segment.start_sec(서버 도출), route=factual.
- emit=None 도 정상 동작(비스트리밍 호출).
"""

from typing import Any

from pydantic import BaseModel

from application.ask_service import AskNoGrounding, AskSuccess, ask
from domain.models import Segment
from graph.build import build_ask_graph
from ports.llm_client import Message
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
    def __init__(self, *, answer: str, citations: list[tuple[str, str]]) -> None:
        self._answer = answer
        self._citations = citations

    def complete(self, messages: list[Message], schema: Any = None) -> Any:
        # router 의 LLM fallback 용(신호어 없는 factual 질의). answer 는 stream_structured 만 사용.
        return schema(route="factual")

    def stream_structured(
        self,
        messages: list[Message],
        schema: type[BaseModel],
        *,
        emit: Any = None,
        text_field: str = "answer",
    ) -> BaseModel:
        if emit is not None:
            for i in range(0, len(self._answer), 4):
                emit(self._answer[i : i + 4])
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


def _graph(*, hits: list[SearchHit], sparse: list[tuple[str, float]], llm: _FakeLLM) -> Any:
    return build_ask_graph(
        embedder=_FakeEmbedder(),
        vector_store=_FakeVectorStore(hits),
        sparse_index=_FakeSparseIndex(sparse),
        llm=llm,
    )


def _ask(*, hits, sparse, citations, emit=None):
    graph = _graph(hits=hits, sparse=sparse, llm=_FakeLLM(answer=ANSWER, citations=citations))
    return ask(graph, "u1", VIDEO_ID, QUERY, emit=emit)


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


def test_grounded_answer_streams_and_derives_anchor() -> None:
    received: list[str] = []
    result = _ask(
        hits=[_hit("c1", start=18, end=24, text=QUOTE)],
        sparse=[("c1", 2.0)],
        citations=[("c1", QUOTE)],
        emit=received.append,
    )

    assert "".join(received) == ANSWER  # 델타 누적 == 답 전체
    assert isinstance(result, AskSuccess)
    assert result.route == "factual"
    assert len(result.citations) == 1
    assert result.citations[0].chunk_id == "c1"
    assert result.citations[0].anchor_sec == 18  # 매칭 Segment.start_sec, 서버 도출
    assert result.latency_ms >= 0


def test_quote_mismatch_gives_no_grounding_after_streaming() -> None:
    received: list[str] = []
    # 게이트는 통과(본문 있음)해 델타는 흐르지만, quote 가 어느 Segment 와도 안 맞아 citation 탈락.
    result = _ask(
        hits=[_hit("c1", start=18, end=24, text=QUOTE)],
        sparse=[("c1", 2.0)],
        citations=[("c1", "원문에 없는 엉뚱한 인용")],
        emit=received.append,
    )

    assert received != []  # 이미 스트리밍됨(사후 안전망)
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

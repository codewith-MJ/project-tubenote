"""run_eval 테스트 — 라우터 전용 그래프를 가짜 LLM 으로 돌려 EvalRunRecord 매핑·크래시 처리 검증.

키워드 경로는 LLM 을 안 타고, 키워드 없는 질문만 LLM fallback 을 탄다. 그래서 가짜 LLM 의
complete 를 raise 로 두면 키워드 케이스는 통과하고 fallback 케이스만 크래시한다(부분 실패 시나리오).
langsmith_run_id 는 LangGraph 콜백 내부 동작이라 계약 수준(None 또는 str)까지만 단언한다 —
실제 캡처 가치는 라이브 트레이싱이 도는 U4 에서 검증한다.
"""

from typing import Any

from application.retrieve_service import RetrievedChunk
from domain.citation import Citation, RawCitation
from domain.models import Segment
from domain.routing import Route
from eval.runner import _record_from_state, run_eval
from eval.schema import EvalCase, RetrievedSpan
from graph.build import build_routing_graph
from graph.state import AgentState
from ports.llm_client import Message

VIDEO_ID = "dQw4w9WgXcQ"


class _FakeLLM:
    """router 의 LLM 분류만 흉내낸다. answer 노드는 라우터 그래프에 없어 미사용.

    raise_on_query_substring 이 주어지면 그 부분문자열이 든 질의에서만 raise 한다
    (부분 실패 시나리오 — 특정 케이스만 크래시).
    """

    def __init__(
        self,
        *,
        route: str = "factual",
        raise_on_complete: bool = False,
        raise_on_query_substring: str | None = None,
    ) -> None:
        self._route = route
        self._raise = raise_on_complete
        self._raise_substring = raise_on_query_substring

    def complete(
        self, messages: list[Message], schema: Any = None, *, temperature: float | None = None
    ) -> Any:
        query = messages[-1].content
        if self._raise or (self._raise_substring is not None and self._raise_substring in query):
            raise RuntimeError("LLM down")
        return schema(route=self._route)


def _case(case_id: str, question: str, expected_route: Route) -> EvalCase:
    return EvalCase(
        case_id=case_id,
        video_id=VIDEO_ID,
        question=question,
        expected_route=expected_route,
    )


def test_run_eval_overview_case_recorded() -> None:
    """LLM 이 overview 로 분류한 결과가 레코드에 case_id·predicted_route 로 채워진다."""
    graph = build_routing_graph(_FakeLLM(route="overview"))
    records = run_eval(graph, [_case("c1", "이 영상 요약해줘", "overview")])

    assert len(records) == 1
    rec = records[0]
    assert rec.case_id == "c1"
    assert rec.predicted_route == "overview"
    # 라우터 전용 그래프는 fallback 미경유 → 원 분류가 답변 경로와 같고 fallback_used=False
    assert rec.answer_route == "overview"
    assert rec.fallback_used is False
    # 계약 수준만: 잡혔으면 str, 못 잡았으면 None (둘 다 허용)
    assert rec.langsmith_run_id is None or isinstance(rec.langsmith_run_id, str)


def test_run_eval_factual_case_recorded() -> None:
    """LLM 이 분류한 route(factual)가 그대로 기록된다."""
    graph = build_routing_graph(_FakeLLM(route="factual"))
    records = run_eval(graph, [_case("c2", "칼파시가 만든 게 뭐야?", "factual")])

    assert records[0].predicted_route == "factual"


def test_run_eval_leaves_downstream_fields_default() -> None:
    """라우터 전용 그래프라 검색·답변 칸은 기본값(빈 값/None)으로 남는다(#48 은 route 만 채점)."""
    graph = build_routing_graph(_FakeLLM())
    rec = run_eval(graph, [_case("c1", "이 영상 요약해줘", "overview")])[0]

    assert rec.retrieved_chunk_ids == []
    assert rec.reranked_chunk_ids == []
    assert rec.answer is None
    assert rec.citations == []


def test_run_eval_records_none_on_crash() -> None:
    """invoke 가 예외로 터지면 predicted_route=None 으로 기록하고 예외를 밖으로 흘리지 않는다."""
    graph = build_routing_graph(_FakeLLM(raise_on_complete=True))
    rec = run_eval(graph, [_case("boom", "칼파시가 만든 게 뭐야?", "factual")])[0]

    assert rec.case_id == "boom"
    assert rec.predicted_route is None
    assert rec.retrieved_chunk_ids == []
    assert rec.answer is None


def test_run_eval_partial_failure_preserves_other_cases() -> None:
    """한 건이 크래시해도 나머지 케이스는 정상 기록되고 길이·순서가 보존된다."""
    graph = build_routing_graph(_FakeLLM(route="overview", raise_on_query_substring="칼파시"))
    cases = [
        _case("ok1", "이 영상 요약해줘", "overview"),  # LLM overview → 통과
        _case("boom", "칼파시가 만든 게 뭐야?", "factual"),  # 이 질의만 LLM raise → 크래시
        _case("ok2", "전체적으로 무슨 내용이야?", "overview"),  # LLM overview → 통과
    ]

    records = run_eval(graph, cases)

    assert [r.case_id for r in records] == ["ok1", "boom", "ok2"]
    assert records[0].predicted_route == "overview"
    assert records[1].predicted_route is None
    assert records[2].predicted_route == "overview"


def _chunk(
    chunk_id: str,
    start: int | None,
    end: int | None,
    *,
    text: str | None = None,
    segments: tuple[Segment, ...] | None = None,
) -> RetrievedChunk:
    """매핑 단위테스트용 RetrievedChunk. sparse-only 는 start/end/text=None 로 만든다."""
    return RetrievedChunk(
        chunk_id=chunk_id,
        score=1.0,
        dense_score=1.0,
        sparse_score=None,
        text=text,
        start_sec=start,
        end_sec=end,
        chapter_index=None,
        segments=segments,
    )


def test_record_maps_retrieved_chunks_to_spans_preserving_order_and_none() -> None:
    """retrieved_chunks → retrieved_spans 매핑: 검색 순위 순서·sparse-only None 을 보존한다."""
    state: AgentState = {
        "route": "factual",
        "retrieved_chunks": [
            _chunk("a", 80, 95),
            _chunk("b", None, None),  # sparse-only → 시간 None
            _chunk("c", 200, 210),
        ],
    }

    rec = _record_from_state("c1", state, None)

    assert rec.retrieved_spans == [
        RetrievedSpan(chunk_id="a", start_sec=80, end_sec=95),
        RetrievedSpan(chunk_id="b", start_sec=None, end_sec=None),
        RetrievedSpan(chunk_id="c", start_sec=200, end_sec=210),
    ]
    # chunk_ids 와 같은 순위 순서(계약 불변 schema.py:80-82)
    assert rec.retrieved_chunk_ids == ["a", "b", "c"]


def test_record_maps_reranked_chunks_to_spans() -> None:
    """reranked_chunks 가 있으면 reranked_spans 도 같은 방식으로 채워진다(factual rerank 경로)."""
    state: AgentState = {
        "route": "factual",
        "retrieved_chunks": [_chunk("a", 80, 95)],
        "reranked_chunks": [_chunk("a", 80, 95)],
    }

    rec = _record_from_state("c1", state, None)

    assert rec.reranked_spans == [RetrievedSpan(chunk_id="a", start_sec=80, end_sec=95)]


def test_record_derives_anchor_secs_for_factual_route() -> None:
    """factual: citation quote 가 Segment 와 매칭되면 anchor_sec = 매칭 Segment.start_sec."""
    seg = Segment(start_sec=84, end_sec=90, text="칼파시를 만들었습니다")
    state: AgentState = {
        "route": "factual",
        "retrieved_chunks": [_chunk("a", 80, 95, segments=(seg,))],
        "citations": [RawCitation(chunk_id="a", quote="칼파시")],
        "draft_answer": "답변",
    }

    rec = _record_from_state("c1", state, None)

    assert rec.predicted_anchor_secs == [84]


def test_record_derives_anchor_from_retrieved_when_no_reranked() -> None:
    """overview 처럼 reranked 키가 없으면 retrieved 청크로 폴백해 anchor 를 도출한다(ask 흐름 미러)."""
    state: AgentState = {
        "route": "overview",
        "retrieved_chunks": [_chunk("a", 120, 180, text="이 영상은 요리 강좌입니다")],
        "citations": [RawCitation(chunk_id="a", quote="요리 강좌")],
        "draft_answer": "요약",
    }

    rec = _record_from_state("c1", state, None)

    # overview anchor 는 Chapter 시작(chunk.start_sec)
    assert rec.predicted_anchor_secs == [120]


def test_record_anchor_secs_empty_when_no_citations() -> None:
    """route 는 있어도 citation 0건이면 predicted_anchor_secs 는 빈 리스트(도출 대상 없음)."""
    state: AgentState = {
        "route": "factual",
        "retrieved_chunks": [_chunk("a", 80, 95)],
    }

    rec = _record_from_state("c1", state, None)

    assert rec.predicted_anchor_secs == []


def test_record_scores_original_route_when_fallback() -> None:
    """#62 fallback: 채점 대상 predicted_route 는 라우터 원 분류(overview)여야 한다.

    fallback 이 route 를 factual 로 교정해 답을 찾았어도, 라우터 성적은 원 분류 기준이라야
    정직하다(fallback 이 라우터 실수를 덮어준 것). answer_route 에 실제 답변 경로를 따로 남긴다.
    """
    state: AgentState = {
        "route": "factual",
        "original_route": "overview",
        "fallback_used": True,
    }

    rec = _record_from_state("c1", state, None)

    assert rec.predicted_route == "overview"  # 채점 = 원 분류
    assert rec.answer_route == "factual"  # 실제 답 만든 경로
    assert rec.fallback_used is True


def test_record_normal_route_leaves_fallback_fields_default() -> None:
    """fallback 미발동(original_route 키 없음): predicted_route=answer_route=route, fallback_used=False."""
    state: AgentState = {"route": "factual"}

    rec = _record_from_state("c1", state, None)

    assert rec.predicted_route == "factual"
    assert rec.answer_route == "factual"
    assert rec.fallback_used is False


def test_record_reuses_validated_citations_for_anchor() -> None:
    """검증 결과가 state 에 있으면 재도출 없이 그 anchor_sec 을 그대로 쓴다(이중 검증 회피).

    validate 노드(그래프)가 이미 낸 validated_citations 를 소비 — citations/chunks 없이도
    anchor 가 나오는 것으로 재사용을 증명한다.
    """
    state: AgentState = {
        "route": "factual",
        "validated_citations": [Citation(chunk_id="a", quote="칼파시", anchor_sec=84)],
    }

    rec = _record_from_state("c1", state, None)

    assert rec.predicted_anchor_secs == [84]


def test_record_fallback_full_shape() -> None:
    """fallback full-graph 레코드의 결합 형태를 한 건으로 잠근다(U8 trap 흡수 증명이 의존).

    실제 재진입 후 최종 state: route=factual(2차), original_route=overview(라우터 원 분류),
    fallback_used=True, validated_citations=2차 factual 검증 결과. 이 한 레코드에서 원 분류 채점·
    실제 답변 경로·anchor 재사용이 동시에 맞아야 한다(분리 테스트만으론 결합 회귀를 못 잡음).
    """
    state: AgentState = {
        "route": "factual",
        "original_route": "overview",
        "fallback_used": True,
        "validated_citations": [Citation(chunk_id="a", quote="칼파시", anchor_sec=84)],
    }

    rec = _record_from_state("c1", state, None)

    assert rec.predicted_route == "overview"  # 채점 = 라우터 원 분류(miss 로 정직 집계)
    assert rec.answer_route == "factual"  # 실제 답 만든 경로
    assert rec.fallback_used is True
    assert rec.predicted_anchor_secs == [84]  # 2차 validated_citations 재사용

"""run_eval 테스트 — 라우터 전용 그래프를 가짜 LLM 으로 돌려 EvalRunRecord 매핑·크래시 처리 검증.

키워드 경로는 LLM 을 안 타고, 키워드 없는 질문만 LLM fallback 을 탄다. 그래서 가짜 LLM 의
complete 를 raise 로 두면 키워드 케이스는 통과하고 fallback 케이스만 크래시한다(부분 실패 시나리오).
langsmith_run_id 는 LangGraph 콜백 내부 동작이라 계약 수준(None 또는 str)까지만 단언한다 —
실제 캡처 가치는 라이브 트레이싱이 도는 U4 에서 검증한다.
"""

from typing import Any

from domain.routing import Route
from eval.runner import run_eval
from eval.schema import EvalCase
from graph.build import build_routing_graph
from ports.llm_client import Message

VIDEO_ID = "dQw4w9WgXcQ"


class _FakeLLM:
    """router 의 LLM fallback 만 흉내낸다. answer 노드는 라우터 그래프에 없어 미사용."""

    def __init__(self, *, route: str = "factual", raise_on_complete: bool = False) -> None:
        self._route = route
        self._raise = raise_on_complete

    def complete(self, messages: list[Message], schema: Any = None) -> Any:
        if self._raise:
            raise RuntimeError("LLM down")
        return schema(route=self._route)


def _case(case_id: str, question: str, expected_route: Route) -> EvalCase:
    return EvalCase(
        case_id=case_id,
        video_id=VIDEO_ID,
        question=question,
        expected_route=expected_route,
    )


def test_run_eval_keyword_case_routes_overview() -> None:
    """'요약' 키워드 → LLM 없이 overview 로 분류, 레코드에 case_id·predicted_route 가 채워진다."""
    graph = build_routing_graph(_FakeLLM())
    records = run_eval(graph, [_case("c1", "이 영상 요약해줘", "overview")])

    assert len(records) == 1
    rec = records[0]
    assert rec.case_id == "c1"
    assert rec.predicted_route == "overview"
    # 계약 수준만: 잡혔으면 str, 못 잡았으면 None (둘 다 허용)
    assert rec.langsmith_run_id is None or isinstance(rec.langsmith_run_id, str)


def test_run_eval_llm_fallback_case_routes_factual() -> None:
    """키워드 없는 질문 → LLM fallback 이 분류한 route(factual)가 그대로 기록된다."""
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
    # 키워드 없는 질문 → LLM 경로 강제 → complete 가 raise
    rec = run_eval(graph, [_case("boom", "칼파시가 만든 게 뭐야?", "factual")])[0]

    assert rec.case_id == "boom"
    assert rec.predicted_route is None
    assert rec.retrieved_chunk_ids == []
    assert rec.answer is None


def test_run_eval_partial_failure_preserves_other_cases() -> None:
    """한 건이 크래시해도 나머지 케이스는 정상 기록되고 길이·순서가 보존된다."""
    graph = build_routing_graph(_FakeLLM(raise_on_complete=True))
    cases = [
        _case("ok1", "이 영상 요약해줘", "overview"),  # 키워드 → LLM 미호출 → 통과
        _case("boom", "칼파시가 만든 게 뭐야?", "factual"),  # 키워드 없음 → LLM raise → 크래시
        _case("ok2", "전체적으로 무슨 내용이야?", "overview"),  # 키워드 → 통과
    ]

    records = run_eval(graph, cases)

    assert [r.case_id for r in records] == ["ok1", "boom", "ok2"]
    assert records[0].predicted_route == "overview"
    assert records[1].predicted_route is None
    assert records[2].predicted_route == "overview"

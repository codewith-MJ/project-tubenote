"""evaluate_routing 테스트 — 라우팅 평가 파이프라인 합성(실행→채점→리포트)을 가짜 LLM 으로 검증.

evaluate_routing 은 run_eval·score_routing·format_routing_report 의 연결 순서만 책임진다(각 부품은
test_runner·test_routing_eval·test_report 가 개별 검증). 여기선 가짜 LLM 으로 그래프를 돌려 합성 결과
마크다운에 핵심 신호(정확도·route별·틀린 case_id)가 드러나는지만 본다 — 리포트의 정확한 포맷은
test_report 가, 라이브 배선(실제 OpenAI)은 U4 라이브 실행이 검증한다.
"""

from typing import Any

from application.retrieve_service import RetrievedChunk
from domain.routing import Route
from eval.cli import evaluate_full, evaluate_routing
from eval.schema import EvalCase, ExpectedSpan
from graph.build import build_routing_graph
from ports.llm_client import Message

VIDEO_ID = "dQw4w9WgXcQ"


class _FakeLLM:
    """router 의 LLM 분류만 흉내낸다 — 모든 질의가 complete 를 탄다(#54).

    한 fake 로 overview·factual 케이스를 함께 돌리기 위해 '요약' 질의는 overview,
    나머지는 생성자 route 로 응답한다(실 LLM 의 분류를 결정적으로 흉내).
    """

    def __init__(self, *, route: str = "factual") -> None:
        self._route = route

    def complete(
        self, messages: list[Message], schema: Any = None, *, temperature: float | None = None
    ) -> Any:
        route = "overview" if "요약" in messages[-1].content else self._route
        return schema(route=route)


def _case(case_id: str, question: str, expected_route: Route) -> EvalCase:
    return EvalCase(
        case_id=case_id,
        video_id=VIDEO_ID,
        question=question,
        expected_route=expected_route,
    )


def _chunk(chunk_id: str, start_sec: int, end_sec: int) -> RetrievedChunk:
    """시간 정보만 의미 있는 검색 청크(나머지 payload 는 더미)."""
    return RetrievedChunk(
        chunk_id=chunk_id,
        score=1.0,
        dense_score=1.0,
        sparse_score=None,
        text="더미",
        start_sec=start_sec,
        end_sec=end_sec,
        chapter_index=0,
        segments=None,
    )


class _FakeFullGraph:
    """full ask 그래프를 흉내내는 가짜 — invoke 만 있으면 run_eval 이 불투명 경계로 쓴다.

    route + 검색 청크를 돌려준다. citations 는 비워(_derive_anchor_secs 가 즉시 [] 반환 →
    validate_for_route 호출 회피) 인프라 없이 합성을 검증한다.
    """

    def __init__(self, *, route: str, chunk: RetrievedChunk) -> None:
        self._route = route
        self._chunk = chunk

    def invoke(self, state: dict[str, Any], config: Any = None) -> dict[str, Any]:
        return {
            "route": self._route,
            "retrieved_chunks": [self._chunk],
            "reranked_chunks": [],
            "draft_answer": "답변",
            "citations": [],
        }


def test_evaluate_routing_all_correct_reports_full_accuracy() -> None:
    """예측이 모두 정답과 일치하면 리포트에 100% 정확도가 드러난다."""
    graph = build_routing_graph(_FakeLLM(route="factual"))
    cases = [
        _case("ov", "이 영상 요약해줘", "overview"),  # LLM → overview, 정답 일치
        _case("fa", "칼파시가 만든 게 뭐야?", "factual"),  # LLM → factual, 정답 일치
    ]

    report = evaluate_routing(graph, cases)

    assert "전체 정확도" in report
    assert "100.0%" in report
    # route별 분해가 양쪽 모두 드러난다.
    assert "factual" in report
    assert "overview" in report


def test_evaluate_routing_reports_mismatch_case() -> None:
    """예측이 정답과 엇갈리면 틀린 case_id 와 0% 가 리포트에 드러난다."""
    graph = build_routing_graph(_FakeLLM(route="factual"))
    # fake LLM 이 overview 로 예측하지만 정답은 factual 로 라벨 → 불일치.
    cases = [_case("miss", "이 영상 요약해줘", "factual")]

    report = evaluate_routing(graph, cases)

    assert "miss" in report  # 틀린 케이스 표에 노출
    assert "0.0%" in report


def test_evaluate_full_concatenates_three_reports() -> None:
    """full 그래프 합성은 routing·retrieval·anchor 3리포트를 한 번에 낸다(라벨 없으면 skipped)."""
    graph = _FakeFullGraph(route="factual", chunk=_chunk("c1", 10, 20))
    cases = [
        _case("a", "칼파시가 만든 게 뭐야?", "factual"),
        _case("b", "이 영상 요약해줘", "overview"),
    ]

    report = evaluate_full(graph, cases, k=50)

    assert "Routing Eval 리포트" in report
    assert "Retrieval Eval 리포트" in report
    assert "Anchor Eval 리포트" in report
    # 라벨(expected_spans·expected_anchor_sec)이 없어 검색·앵커는 전부 skipped 로 렌더된다.
    assert "skipped" in report.lower() or "미라벨" in report


def test_evaluate_full_scores_labeled_case() -> None:
    """expected_spans 가 있으면 검색 리포트에 0이 아닌 coverage_recall 이 합성을 거쳐 뜬다."""
    graph = _FakeFullGraph(route="factual", chunk=_chunk("c1", 10, 20))
    labeled = EvalCase(
        case_id="labeled",
        video_id=VIDEO_ID,
        question="칼파시가 만든 게 뭐야?",
        expected_route="factual",
        expected_spans=[ExpectedSpan(start_sec=10, end_sec=20)],
    )

    report = evaluate_full(graph, [labeled], k=50)

    # 검색 청크(10~20초)가 정답 구간(10~20초)을 덮으므로 coverage_recall = 1.0.
    assert "1.000" in report

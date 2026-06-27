"""evaluate_routing 테스트 — 라우팅 평가 파이프라인 합성(실행→채점→리포트)을 가짜 LLM 으로 검증.

evaluate_routing 은 run_eval·score_routing·format_routing_report 의 연결 순서만 책임진다(각 부품은
test_runner·test_routing_eval·test_report 가 개별 검증). 여기선 가짜 LLM 으로 그래프를 돌려 합성 결과
마크다운에 핵심 신호(정확도·route별·틀린 case_id)가 드러나는지만 본다 — 리포트의 정확한 포맷은
test_report 가, 라이브 배선(실제 OpenAI)은 U4 라이브 실행이 검증한다.
"""

from typing import Any

from domain.routing import Route
from eval.cli import evaluate_routing
from eval.schema import EvalCase
from graph.build import build_routing_graph
from ports.llm_client import Message

VIDEO_ID = "dQw4w9WgXcQ"


class _FakeLLM:
    """router 의 LLM fallback 만 흉내낸다(키워드 없는 질문만 complete 를 탄다)."""

    def __init__(self, *, route: str = "factual") -> None:
        self._route = route

    def complete(self, messages: list[Message], schema: Any = None) -> Any:
        return schema(route=self._route)


def _case(case_id: str, question: str, expected_route: Route) -> EvalCase:
    return EvalCase(
        case_id=case_id,
        video_id=VIDEO_ID,
        question=question,
        expected_route=expected_route,
    )


def test_evaluate_routing_all_correct_reports_full_accuracy() -> None:
    """예측이 모두 정답과 일치하면 리포트에 100% 정확도가 드러난다."""
    graph = build_routing_graph(_FakeLLM(route="factual"))
    cases = [
        _case("kw", "이 영상 요약해줘", "overview"),  # 키워드 → overview, 정답 일치
        _case("llm", "칼파시가 만든 게 뭐야?", "factual"),  # LLM → factual, 정답 일치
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
    # "요약" 키워드 → overview 로 예측되지만 정답은 factual 로 라벨 → 불일치.
    cases = [_case("miss", "이 영상 요약해줘", "factual")]

    report = evaluate_routing(graph, cases)

    assert "miss" in report  # 틀린 케이스 표에 노출
    assert "0.0%" in report

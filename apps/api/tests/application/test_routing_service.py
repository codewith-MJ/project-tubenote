"""routing_service 단위 테스트 — 키워드 우선 → LLM fallback 분기 검증.

키워드가 잡으면 LLM 을 부르지 않고(결정적·빠름), 놓치면 LLM few-shot 으로 분류한다.
빈 질의는 LLM 없이 factual 기본, LLM 호출 실패는 전파한다.
"""

from typing import Any

import pytest

from application.routing_service import classify_route
from ports.llm_client import Message


class FakeLLMClient:
    """fallback 검증용 fake. complete 호출 시 route 를 schema 로 응답하고 messages 를 기록.

    error 가 주어지면 호출 시 그 예외를 던진다.
    """

    def __init__(self, *, route: str = "factual", error: Exception | None = None) -> None:
        self._route = route
        self._error = error
        self.calls: list[list[Message]] = []
        self.temperatures: list[float | None] = []

    def complete(
        self, messages: list[Message], schema: Any = None, *, temperature: float | None = None
    ) -> Any:
        self.calls.append(messages)
        self.temperatures.append(temperature)
        if self._error is not None:
            raise self._error
        return schema(route=self._route)


def test_keyword_hit_returns_overview_without_calling_llm() -> None:
    llm = FakeLLMClient(route="factual")  # 호출되면 factual을 주지만 호출되면 안 됨
    assert classify_route("전체 내용을 요약해줘", llm) == "overview"
    assert llm.calls == []  # 키워드가 잡았으면 LLM 미호출


def test_keyword_miss_falls_back_to_llm() -> None:
    llm = FakeLLMClient(route="factual")
    assert classify_route("핵심 개념 A가 뭐야?", llm) == "factual"
    assert len(llm.calls) == 1  # 모호어라 키워드 미스 → LLM 호출

    messages = llm.calls[0]  # 질의가 그대로 user 메시지로 LLM 에 전달되는지(배선 검증)
    assert messages[0].role == "system"
    assert messages[-1].role == "user"
    assert messages[-1].content == "핵심 개념 A가 뭐야?"


def test_llm_fallback_can_return_overview() -> None:
    """키워드를 놓쳤지만(핵심·개념 제외어) LLM 이 overview 로 판단하는 경우."""
    llm = FakeLLMClient(route="overview")
    assert classify_route("이 영상 핵심 3가지 알려줘", llm) == "overview"
    assert len(llm.calls) == 1


def test_router_llm_call_uses_temperature_zero() -> None:
    """라우터 LLM 호출은 temperature=0 으로 결정성을 확보한다(키워드 제거 대비)."""
    llm = FakeLLMClient(route="factual")
    classify_route("저자가 추천한 책은?", llm)  # 신호어 없음 → LLM 경유
    assert llm.temperatures == [0.0]


@pytest.mark.parametrize("query", ["", "   ", "\n\t"])
def test_blank_query_is_factual_without_llm(query: str) -> None:
    llm = FakeLLMClient(route="overview")
    assert classify_route(query, llm) == "factual"
    assert llm.calls == []  # 빈 질의는 LLM 낭비 없이 기본값


def test_llm_error_propagates() -> None:
    """fallback LLM 호출 실패는 삼키지 않고 전파한다."""
    boom = RuntimeError("LLM 다운")
    llm = FakeLLMClient(error=boom)
    with pytest.raises(RuntimeError, match="LLM 다운"):
        classify_route("저자가 추천한 책은?", llm)  # 신호어 없음 → LLM 경유

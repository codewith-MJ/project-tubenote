"""routing_service 단위 테스트 — LLM few-shot 단독 분류 검증.

모든 질의가 LLM 분류를 거친다(#54 — 표면어 단락 없음). 빈 질의는 LLM 없이 factual 기본,
LLM 호출 실패는 전파한다.
"""

from typing import Any

import pytest

from application.routing_service import classify_route
from ports.llm_client import Message


class FakeLLMClient:
    """라우터 LLM fake. complete 호출 시 route 를 schema 로 응답하고 messages 를 기록.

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


def test_summary_trap_query_is_delegated_to_llm() -> None:
    """'요약'이 들어도 특정 대상 질의는 LLM 판단을 거친다(#54 — 키워드 단락 제거)."""
    llm = FakeLLMClient(route="factual")
    assert classify_route("X 개념을 요약해줘", llm) == "factual"
    assert len(llm.calls) == 1  # 표면어에 단락되지 않고 LLM 에 위임


def test_query_is_passed_to_llm_as_user_message() -> None:
    llm = FakeLLMClient(route="factual")
    assert classify_route("핵심 개념 A가 뭐야?", llm) == "factual"
    assert len(llm.calls) == 1

    messages = llm.calls[0]  # 질의가 그대로 user 메시지로 LLM 에 전달되는지(배선 검증)
    assert messages[0].role == "system"
    assert messages[-1].role == "user"
    assert messages[-1].content == "핵심 개념 A가 뭐야?"


def test_llm_can_return_overview() -> None:
    """'핵심' 같은 모호어 질의를 LLM 이 overview 로 판단하는 경우."""
    llm = FakeLLMClient(route="overview")
    assert classify_route("이 영상 핵심 3가지 알려줘", llm) == "overview"
    assert len(llm.calls) == 1


def test_router_llm_call_uses_temperature_zero() -> None:
    """라우터 LLM 호출은 temperature=0 으로 결정성을 확보한다(라우팅 100%가 LLM 경로)."""
    llm = FakeLLMClient(route="factual")
    classify_route("저자가 추천한 책은?", llm)
    assert llm.temperatures == [0.0]


@pytest.mark.parametrize("query", ["", "   ", "\n\t"])
def test_blank_query_is_factual_without_llm(query: str) -> None:
    llm = FakeLLMClient(route="overview")
    assert classify_route(query, llm) == "factual"
    assert llm.calls == []  # 빈 질의는 LLM 낭비 없이 기본값


def test_llm_error_propagates() -> None:
    """LLM 호출 실패는 삼키지 않고 전파한다."""
    boom = RuntimeError("LLM 다운")
    llm = FakeLLMClient(error=boom)
    with pytest.raises(RuntimeError, match="LLM 다운"):
        classify_route("저자가 추천한 책은?", llm)

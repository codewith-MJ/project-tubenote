"""LLM 호출 포트 (PRD 0001 §Ports).

구체 모델(OpenAI 등)에 직접 의존하지 않도록 application 은 이 인터페이스만 본다.
구조화 출력: `schema` 지정 시 해당 pydantic 모델 인스턴스를, 미지정 시 텍스트를 돌려준다.
스트리밍은 Ask SSE 단위에서 추가 예정.
"""

from dataclasses import dataclass
from typing import Protocol, TypeVar, overload

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class Message:
    """LLM 대화 메시지 1개. role 은 "system" | "user" | "assistant"."""

    role: str
    content: str


class LLMClient(Protocol):
    @overload
    def complete(self, messages: list[Message]) -> str: ...
    @overload
    def complete(self, messages: list[Message], schema: type[T]) -> T: ...
    def complete(self, messages: list[Message], schema: type[T] | None = None) -> str | T: ...

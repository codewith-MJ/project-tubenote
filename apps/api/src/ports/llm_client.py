"""LLM 호출 포트 (PRD 0001 §Ports).

구체 모델(OpenAI 등)에 직접 의존하지 않도록 application 은 이 인터페이스만 본다.
구조화 출력: `schema` 지정 시 해당 pydantic 모델 인스턴스를, 미지정 시 텍스트를 돌려준다.
스트리밍: `stream_structured` 는 구조화 출력을 흘리면서 `text_field` 의 증가분을 emit 으로
전달하고, 종료 시 최종 파싱 인스턴스를 돌려준다(Ask SSE 가 토큰 단위로 답을 흘릴 때 사용).
"""

from collections.abc import Callable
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
    def complete(self, messages: list[Message], *, temperature: float | None = None) -> str: ...
    @overload
    def complete(
        self, messages: list[Message], schema: type[T], *, temperature: float | None = None
    ) -> T: ...
    def complete(
        self,
        messages: list[Message],
        schema: type[T] | None = None,
        *,
        temperature: float | None = None,
    ) -> str | T:
        """`temperature=None` 이면 제공자 기본값(비지정). 결정성이 필요한 호출(라우터)만 0 을 준다."""
        ...

    def stream_structured(
        self,
        messages: list[Message],
        schema: type[T],
        *,
        emit: Callable[[str], None] | None = None,
        text_field: str = "answer",
        temperature: float | None = None,
    ) -> T:
        """구조화 출력을 스트리밍하며 `text_field` 의 증가분을 emit 으로 흘린다.

        계약:
        - 진행 중 `text_field` 값의 새로 늘어난 조각(델타)을 순서대로 `emit(delta)` 호출.
          emit 으로 받은 델타를 이어붙이면 최종 `text_field` 텍스트가 복원된다(델타 합 == 전체).
        - 종료 시 최종 파싱된 `schema` 인스턴스를 반환.
        - `emit=None` 이면 델타 없이 최종 객체만 반환(비스트리밍 컨텍스트·테스트용).
        - `temperature=None` 이면 제공자 기본값(비지정) — `complete` 와 같은 계약.
        """
        ...

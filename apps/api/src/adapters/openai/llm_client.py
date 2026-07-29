"""LLMClient 포트의 OpenAI 구현 (Chat Completions, 기본 gpt-4o-mini).

구조화 출력은 chat.completions.parse(response_format=<pydantic 모델>)로 받아
.parsed 인스턴스를 그대로 돌려준다. 텍스트는 chat.completions.create 의 content.

스트리밍(stream_structured)은 chat.completions.stream 으로 구조화 출력을 흘린다. SDK 가
부분 JSON 을 partial 파싱해 content.delta 이벤트마다 .parsed(부분 dict)를 주므로,
text_field 누적값의 증가분만 추려 emit 으로 전달한다(.delta 는 JSON 원시 조각이라 사용 불가).
최종 파싱 인스턴스는 stream.get_final_completion() 으로 받는다.

테스트·버전 견고성을 위해 SDK 의 create/parse/stream 바운드 메서드를 콜러블로 주입받는다
(ytdlp 어댑터의 fetcher 주입과 동일 패턴). 운영 배선은 from_api_key 가 OpenAI
클라이언트를 만들어 세 메서드를 묶어 넘긴다.

빈 응답(content/parsed 없음)은 fallback 없이 LLMEmptyResponseError 로 throw 한다.
"""

from collections.abc import Callable
from typing import Any, TypeVar, cast, overload

from langsmith.wrappers import wrap_openai
from openai import OpenAI
from pydantic import BaseModel

from ports.llm_client import Message

T = TypeVar("T", bound=BaseModel)

_DEFAULT_MODEL = "gpt-4o-mini"


class LLMEmptyResponseError(Exception):
    """LLM 이 빈 응답(content/parsed 없음)을 돌려줘 처리를 진행할 수 없음."""


class OpenAILLMClient:
    def __init__(
        self,
        *,
        create: Callable[..., Any],
        parse: Callable[..., Any],
        stream: Callable[..., Any],
        model: str = _DEFAULT_MODEL,
    ) -> None:
        self._create = create
        self._parse = parse
        self._stream = stream
        self._model = model

    @classmethod
    def from_api_key(cls, api_key: str, *, model: str = _DEFAULT_MODEL) -> "OpenAILLMClient":
        # wrap_openai: 트레이싱 활성 시 호출마다 토큰·레이턴시를 child span 으로 기록(ADR 0013).
        # 비활성 시 통과(no-op). 주입할 create/parse/stream 을 래핑된 클라이언트에서 가져온다.
        client = wrap_openai(OpenAI(api_key=api_key))
        return cls(
            create=client.chat.completions.create,
            parse=client.chat.completions.parse,
            stream=client.chat.completions.stream,
            model=model,
        )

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
        payload = [{"role": m.role, "content": m.content} for m in messages]
        # None 이면 전달하지 않아 OpenAI 기본값을 유지한다(기존 호출부 무변경).
        extra = {} if temperature is None else {"temperature": temperature}
        if schema is None:
            completion = self._create(model=self._model, messages=payload, **extra)
            content = completion.choices[0].message.content
            if not isinstance(content, str):
                raise LLMEmptyResponseError("LLM 텍스트 응답이 비어 있음")
            return content
        completion = self._parse(
            model=self._model, messages=payload, response_format=schema, **extra
        )
        parsed = completion.choices[0].message.parsed
        if parsed is None:
            raise LLMEmptyResponseError("LLM 구조화 응답(parsed)이 비어 있음")
        return cast(T, parsed)

    def stream_structured(
        self,
        messages: list[Message],
        schema: type[T],
        *,
        emit: Callable[[str], None] | None = None,
        text_field: str = "answer",
        temperature: float | None = None,
    ) -> T:
        payload = [{"role": m.role, "content": m.content} for m in messages]
        emitted_len = 0
        extra = {} if temperature is None else {"temperature": temperature}
        # stream_options=include_usage 를 줘야 OpenAI 가 마지막 청크에 토큰 사용량을 실어 준다.
        # 없으면 streaming 응답에 usage 가 없어 wrap_openai 가 토큰을 0 으로 기록한다(ADR 0013).
        # usage 청크는 content.delta 가 아니라 아래 루프가 건너뛰고, get_final_completion 에 반영된다.
        with self._stream(
            model=self._model,
            messages=payload,
            response_format=schema,
            stream_options={"include_usage": True},
            **extra,
        ) as stream:
            for event in stream:
                if emit is None or event.type != "content.delta":
                    continue
                parsed = event.parsed
                if not isinstance(parsed, dict):
                    continue
                value = parsed.get(text_field)
                if not isinstance(value, str) or len(value) <= emitted_len:
                    continue
                emit(value[emitted_len:])
                emitted_len = len(value)
            completion = stream.get_final_completion()
        final = completion.choices[0].message.parsed
        if final is None:
            raise LLMEmptyResponseError("LLM 구조화 스트리밍 응답(parsed)이 비어 있음")
        return cast(T, final)

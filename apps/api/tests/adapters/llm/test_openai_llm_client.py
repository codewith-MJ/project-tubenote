"""OpenAILLMClient 단위 테스트 — 포트 계약 ↔ OpenAI 호출 매핑.

네트워크/실제 SDK 호출 없이, 생성자에 주입한 가짜 create/parse/stream 콜러블로 검증한다:
- Message 목록 → OpenAI messages(dict) 변환·model 전달
- schema 미지정 → 텍스트 반환, 지정 → parsed pydantic 인스턴스 반환·response_format 전달
- 빈 응답(content/parsed None) → LLMEmptyResponseError 명시적 throw(사일런트 금지)
- stream_structured → text_field 델타를 순서대로 emit(델타 합 == 최종 텍스트), 최종 객체 반환
"""

from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel

from adapters.openai.llm_client import LLMEmptyResponseError, OpenAILLMClient
from ports.llm_client import Message


class _Chapters(BaseModel):
    titles: list[str]


def _completion(*, content: str | None = None, parsed: Any = None) -> SimpleNamespace:
    message = SimpleNamespace(content=content, parsed=parsed)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class _Recorder:
    """호출 인자를 기록하고 미리 정한 completion 을 돌려주는 가짜 콜러블."""

    def __init__(self, completion: SimpleNamespace) -> None:
        self._completion = completion
        self.kwargs: dict[str, Any] | None = None

    def __call__(self, **kwargs: Any) -> SimpleNamespace:
        self.kwargs = kwargs
        return self._completion


def _delta(field: str, value: str) -> SimpleNamespace:
    """구조화 스트리밍의 content.delta 이벤트 — .parsed 는 부분 JSON 파싱 dict."""
    return SimpleNamespace(type="content.delta", parsed={field: value})


class _FakeStream:
    """주입된 stream 콜러블 — 호출 시 자기 자신(컨텍스트 매니저 겸 이터러블)을 돌려준다.

    정해진 이벤트 시퀀스를 흘리고, get_final_completion() 으로 최종 completion 을 돌려준다.
    """

    def __init__(self, events: list[SimpleNamespace], final: SimpleNamespace) -> None:
        self._events = events
        self._final = final
        self.kwargs: dict[str, Any] | None = None

    def __call__(self, **kwargs: Any) -> "_FakeStream":
        self.kwargs = kwargs
        return self

    def __enter__(self) -> "_FakeStream":
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False

    def __iter__(self) -> Any:
        return iter(self._events)

    def get_final_completion(self) -> SimpleNamespace:
        return self._final


def _client(
    *,
    create: _Recorder | None = None,
    parse: _Recorder | None = None,
    stream: _FakeStream | None = None,
) -> OpenAILLMClient:
    return OpenAILLMClient(
        create=create or _Recorder(_completion(content="x")),
        parse=parse or _Recorder(_completion(parsed=_Chapters(titles=[]))),
        stream=stream or _FakeStream([], _completion(parsed=_Chapters(titles=[]))),
        model="gpt-4o-mini",
    )


def test_text_completion_returns_content_and_passes_messages() -> None:
    create = _Recorder(_completion(content="안녕하세요"))
    client = _client(create=create)

    result = client.complete([Message("system", "S"), Message("user", "U")])

    assert result == "안녕하세요"
    assert create.kwargs is not None
    assert create.kwargs["model"] == "gpt-4o-mini"
    assert create.kwargs["messages"] == [
        {"role": "system", "content": "S"},
        {"role": "user", "content": "U"},
    ]


def test_structured_completion_returns_parsed_and_passes_schema() -> None:
    expected = _Chapters(titles=["Intro", "Body"])
    parse = _Recorder(_completion(parsed=expected))
    client = _client(parse=parse)

    result = client.complete([Message("user", "U")], _Chapters)

    assert result is expected
    assert parse.kwargs is not None
    assert parse.kwargs["response_format"] is _Chapters
    assert parse.kwargs["model"] == "gpt-4o-mini"


def test_text_completion_passes_temperature_when_given() -> None:
    create = _Recorder(_completion(content="x"))
    client = _client(create=create)

    client.complete([Message("user", "U")], temperature=0.0)

    assert create.kwargs is not None
    assert create.kwargs["temperature"] == 0.0


def test_structured_completion_passes_temperature_when_given() -> None:
    parse = _Recorder(_completion(parsed=_Chapters(titles=[])))
    client = _client(parse=parse)

    client.complete([Message("user", "U")], _Chapters, temperature=0.0)

    assert parse.kwargs is not None
    assert parse.kwargs["temperature"] == 0.0


def test_temperature_omitted_when_not_given() -> None:
    """미전달 시 kwargs 에 temperature 부재 — OpenAI 기본값 유지(기존 동작 보존)."""
    create = _Recorder(_completion(content="x"))
    parse = _Recorder(_completion(parsed=_Chapters(titles=[])))
    client = _client(create=create, parse=parse)

    client.complete([Message("user", "U")])
    client.complete([Message("user", "U")], _Chapters)

    assert create.kwargs is not None and "temperature" not in create.kwargs
    assert parse.kwargs is not None and "temperature" not in parse.kwargs


def test_empty_text_response_raises() -> None:
    client = _client(create=_Recorder(_completion(content=None)))

    with pytest.raises(LLMEmptyResponseError):
        client.complete([Message("user", "U")])


def test_empty_parsed_response_raises() -> None:
    client = _client(parse=_Recorder(_completion(parsed=None)))

    with pytest.raises(LLMEmptyResponseError):
        client.complete([Message("user", "U")], _Chapters)


class _Answer(BaseModel):
    answer: str


def test_stream_structured_emits_deltas_and_returns_parsed() -> None:
    final = _Answer(answer="Hello world")
    stream = _FakeStream(
        events=[
            _delta("answer", "He"),
            _delta("answer", "Hello"),
            _delta("answer", "Hello world"),
        ],
        final=_completion(parsed=final),
    )
    client = _client(stream=stream)
    received: list[str] = []

    result = client.stream_structured([Message("user", "U")], _Answer, emit=received.append)

    assert received == ["He", "llo", " world"]
    assert "".join(received) == "Hello world"
    assert result is final
    assert stream.kwargs is not None
    assert stream.kwargs["response_format"] is _Answer
    assert stream.kwargs["model"] == "gpt-4o-mini"
    assert stream.kwargs["messages"] == [{"role": "user", "content": "U"}]
    # 토큰 사용량을 trace 에 남기려면 streaming 응답에 usage 가 포함되도록 요청해야 한다(ADR 0013).
    assert stream.kwargs["stream_options"] == {"include_usage": True}


def test_stream_structured_without_emit_returns_only_final() -> None:
    final = _Answer(answer="Hello world")
    stream = _FakeStream(
        events=[_delta("answer", "He"), _delta("answer", "Hello world")],
        final=_completion(parsed=final),
    )
    client = _client(stream=stream)

    result = client.stream_structured([Message("user", "U")], _Answer)

    assert result is final


def test_stream_structured_respects_text_field() -> None:
    final = _Answer(answer="ignored")
    stream = _FakeStream(
        events=[_delta("summary", "ab"), _delta("summary", "abc")],
        final=_completion(parsed=final),
    )
    client = _client(stream=stream)
    received: list[str] = []

    client.stream_structured(
        [Message("user", "U")], _Answer, emit=received.append, text_field="summary"
    )

    assert received == ["ab", "c"]


def test_stream_structured_passes_temperature_when_given() -> None:
    stream = _FakeStream(events=[], final=_completion(parsed=_Answer(answer="x")))
    client = _client(stream=stream)

    client.stream_structured([Message("user", "U")], _Answer, temperature=0.2)

    assert stream.kwargs is not None
    assert stream.kwargs["temperature"] == 0.2


def test_stream_structured_temperature_omitted_when_not_given() -> None:
    """미전달 시 kwargs 에 temperature 부재 — OpenAI 기본값 유지(기존 동작 보존)."""
    stream = _FakeStream(events=[], final=_completion(parsed=_Answer(answer="x")))
    client = _client(stream=stream)

    client.stream_structured([Message("user", "U")], _Answer)

    assert stream.kwargs is not None and "temperature" not in stream.kwargs


def test_stream_structured_empty_final_raises() -> None:
    stream = _FakeStream(events=[], final=_completion(parsed=None))
    client = _client(stream=stream)

    with pytest.raises(LLMEmptyResponseError):
        client.stream_structured([Message("user", "U")], _Answer)

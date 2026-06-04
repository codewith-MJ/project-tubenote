"""OpenAILLMClient 단위 테스트 — 포트 계약 ↔ OpenAI 호출 매핑.

네트워크/실제 SDK 호출 없이, 생성자에 주입한 가짜 create/parse 콜러블로 검증한다:
- Message 목록 → OpenAI messages(dict) 변환·model 전달
- schema 미지정 → 텍스트 반환, 지정 → parsed pydantic 인스턴스 반환·response_format 전달
- 빈 응답(content/parsed None) → LLMEmptyResponseError 명시적 throw(사일런트 금지)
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


def _client(*, create: _Recorder | None = None, parse: _Recorder | None = None) -> OpenAILLMClient:
    return OpenAILLMClient(
        create=create or _Recorder(_completion(content="x")),
        parse=parse or _Recorder(_completion(parsed=_Chapters(titles=[]))),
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


def test_empty_text_response_raises() -> None:
    client = _client(create=_Recorder(_completion(content=None)))

    with pytest.raises(LLMEmptyResponseError):
        client.complete([Message("user", "U")])


def test_empty_parsed_response_raises() -> None:
    client = _client(parse=_Recorder(_completion(parsed=None)))

    with pytest.raises(LLMEmptyResponseError):
        client.complete([Message("user", "U")], _Chapters)

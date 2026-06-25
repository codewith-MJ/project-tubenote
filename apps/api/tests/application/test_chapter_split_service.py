"""chapter_split_service 단위 테스트 — fake LLMClient 로 LLM 의미 분할 오케스트레이션 검증.

서비스 책임: 자막 → 프롬프트 → LLMClient(구조화 출력) → 도메인 chapters_from_boundaries.
LLM 호출 실패·빈 결과는 fallback 없이 명시적 throw (PRD 0001 Stage 2).
"""

from typing import Any

import pytest

from application.chapter_split_service import split_chapters
from domain.chapter_split import NoChaptersError
from domain.models import Chapter, Segment
from ports.llm_client import Message

DURATION = 600


class FakeLLMClient:
    """complete(messages, schema) 를 구조적으로 만족하는 fake.

    chapters 가 주어지면 schema(chapters=...) 로 구조화 응답을 흉내내고,
    error 가 주어지면 호출 시 그 예외를 던진다 (LLM 장애 모사).
    """

    def __init__(
        self,
        *,
        chapters: list[dict[str, Any]] | None = None,
        error: Exception | None = None,
    ) -> None:
        self._chapters = chapters or []
        self._error = error
        self.received_messages: list[Message] | None = None

    def complete(self, messages: list[Message], schema: Any = None) -> Any:
        self.received_messages = messages
        if self._error is not None:
            raise self._error
        return schema(chapters=self._chapters)


def _segments() -> list[Segment]:
    return [
        Segment(0, 120, "도입 인사와 오늘 다룰 주제 소개"),
        Segment(120, 500, "핵심 개념을 예제와 함께 설명"),
        Segment(500, 600, "정리와 다음 영상 예고"),
    ]


def test_builds_chapters_from_llm_split() -> None:
    llm = FakeLLMClient(
        chapters=[
            {"title": "도입", "start_sec": 0},
            {"title": "본론", "start_sec": 120},
            {"title": "정리", "start_sec": 500},
        ]
    )
    chapters = split_chapters(duration_sec=DURATION, segments=_segments(), llm=llm)
    assert chapters == [
        Chapter(0, "도입", 0, 120),
        Chapter(1, "본론", 120, 500),
        Chapter(2, "정리", 500, DURATION),
    ]


def test_empty_llm_result_raises_no_chapters() -> None:
    llm = FakeLLMClient(chapters=[])
    with pytest.raises(NoChaptersError):
        split_chapters(duration_sec=DURATION, segments=_segments(), llm=llm)


def test_llm_error_propagates() -> None:
    """LLM 호출 실패는 삼키지 않고 그대로 전파 (Job 실패로 기록되게)."""
    boom = RuntimeError("LLM 다운")
    llm = FakeLLMClient(error=boom)
    with pytest.raises(RuntimeError, match="LLM 다운"):
        split_chapters(duration_sec=DURATION, segments=_segments(), llm=llm)


def test_prompt_includes_transcript_and_duration() -> None:
    llm = FakeLLMClient(chapters=[{"title": "x", "start_sec": 0}])
    split_chapters(duration_sec=DURATION, segments=_segments(), llm=llm)

    assert llm.received_messages is not None
    blob = "\n".join(m.content for m in llm.received_messages)
    assert "핵심 개념을 예제와 함께 설명" in blob  # 자막 본문이 프롬프트에 포함
    assert str(DURATION) in blob  # 영상 길이가 프롬프트에 포함


def test_is_deterministic() -> None:
    payload = [{"title": "도입", "start_sec": 0}, {"title": "본론", "start_sec": 300}]
    first = split_chapters(DURATION, _segments(), FakeLLMClient(chapters=payload))
    second = split_chapters(DURATION, _segments(), FakeLLMClient(chapters=payload))
    assert first == second

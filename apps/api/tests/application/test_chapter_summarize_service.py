"""chapter_summarize_service 단위 테스트 — fake LLMClient 로 Chapter별 요약 생성 검증.

서비스 책임: Chapter 구간 Segment 추출 → 프롬프트 → LLMClient(구조화 출력) → SummaryChunk 조립.
요약은 retrieval 전용(CONTEXT.md chapter_summarize). 학습 노트는 Phase 5 note_init 별개.
LLM 호출은 Chapter당 1회. 빈 구간 Chapter 는 건너뛰고, LLM 실패는 전파한다.
"""

from typing import Any

import pytest

from application.chapter_summarize_service import summarize_chapters
from domain.models import Chapter, Segment, SummaryChunk
from ports.llm_client import Message

VIDEO_ID = "vid123"


class FakeLLMClient:
    """Chapter당 1회 호출되는 summarize 용 fake.

    호출 순서대로 summaries 큐에서 요약을 꺼내 schema(summary=...) 로 응답하고,
    각 호출의 messages 를 calls 에 누적 기록한다 (구간 분리·프롬프트 검증용).
    error 가 주어지면 첫 호출에서 그 예외를 던진다.
    """

    def __init__(
        self,
        *,
        summaries: list[str] | None = None,
        error: Exception | None = None,
    ) -> None:
        self._summaries = list(summaries or [])
        self._error = error
        self.calls: list[list[Message]] = []

    def complete(self, messages: list[Message], schema: Any = None) -> Any:
        self.calls.append(messages)
        if self._error is not None:
            raise self._error
        summary = self._summaries[len(self.calls) - 1] if self._summaries else "요약"
        return schema(summary=summary)


def _chapters() -> list[Chapter]:
    return [
        Chapter(0, "도입", 0, 120),
        Chapter(1, "본론", 120, 500),
    ]


def _segments() -> list[Segment]:
    return [
        Segment(0, 60, "도입 인사와 오늘 다룰 주제 소개"),
        Segment(60, 120, "학습 목표 정리"),
        Segment(120, 300, "핵심 개념 A 를 예제와 함께 설명"),
        Segment(300, 500, "핵심 개념 B 와 결론"),
    ]


def test_builds_one_summary_chunk_per_chapter() -> None:
    llm = FakeLLMClient(summaries=["도입 요약", "본론 요약"])
    result = summarize_chapters(VIDEO_ID, _chapters(), _segments(), llm)

    assert result == [
        SummaryChunk(
            chunk_id="vid123:summary:0",
            video_id=VIDEO_ID,
            chapter_index=0,
            start_sec=0,
            end_sec=120,
            text="도입 요약",
        ),
        SummaryChunk(
            chunk_id="vid123:summary:1",
            video_id=VIDEO_ID,
            chapter_index=1,
            start_sec=120,
            end_sec=500,
            text="본론 요약",
        ),
    ]
    assert len(llm.calls) == 2  # Chapter당 1회


def test_chunk_id_is_deterministic() -> None:
    first = summarize_chapters(VIDEO_ID, _chapters(), _segments(), FakeLLMClient())
    second = summarize_chapters(VIDEO_ID, _chapters(), _segments(), FakeLLMClient())
    assert [c.chunk_id for c in first] == [c.chunk_id for c in second]


def test_skips_chapter_with_no_segments() -> None:
    """구간에 Segment 가 없는 Chapter 는 LLM 호출도, 결과도 없다."""
    chapters = [
        Chapter(0, "내용 있음", 0, 120),
        Chapter(1, "빈 구간", 120, 200),  # 이 구간에 걸치는 Segment 없음
    ]
    segments = [Segment(0, 120, "도입부 내용")]

    llm = FakeLLMClient(summaries=["도입 요약"])
    result = summarize_chapters(VIDEO_ID, chapters, segments, llm)

    assert [c.chapter_index for c in result] == [0]
    assert len(llm.calls) == 1  # 빈 Chapter 는 호출 안 함


def test_prompt_includes_only_own_chapter_transcript() -> None:
    """각 호출 프롬프트에 해당 Chapter 자막만 들어가고 다른 Chapter 자막은 섞이지 않는다."""
    llm = FakeLLMClient(summaries=["a", "b"])
    summarize_chapters(VIDEO_ID, _chapters(), _segments(), llm)

    first_blob = "\n".join(m.content for m in llm.calls[0])
    second_blob = "\n".join(m.content for m in llm.calls[1])

    assert "도입 인사와 오늘 다룰 주제 소개" in first_blob
    assert "핵심 개념 A 를 예제와 함께 설명" not in first_blob  # 본론 자막 누수 금지
    assert "핵심 개념 A 를 예제와 함께 설명" in second_blob
    assert "도입 인사와 오늘 다룰 주제 소개" not in second_blob


def test_summary_uses_chapter_bounds_not_segment_bounds() -> None:
    """Segment 가 Chapter 시작보다 늦게 시작해도 anchor 는 Chapter 시작 시각."""
    chapters = [Chapter(0, "도입", 0, 200)]
    segments = [Segment(30, 120, "30초부터 시작하는 자막")]  # Chapter 시작(0)보다 늦음

    result = summarize_chapters(VIDEO_ID, chapters, segments, FakeLLMClient())

    assert result[0].start_sec == 0  # members[0].start_sec(30) 가 아니라 Chapter 시작
    assert result[0].end_sec == 200


def test_llm_error_propagates() -> None:
    """LLM 호출 실패는 삼키지 않고 그대로 전파 (Job 실패로 기록되게)."""
    boom = RuntimeError("LLM 다운")
    llm = FakeLLMClient(error=boom)
    with pytest.raises(RuntimeError, match="LLM 다운"):
        summarize_chapters(VIDEO_ID, _chapters(), _segments(), llm)

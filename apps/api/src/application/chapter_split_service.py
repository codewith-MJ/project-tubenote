"""chapter_split (Stage 2): 자막을 LLM 에 넘겨 의미 단위 Chapter 로 분할.

native 목차·시간 윈도우 fallback 을 두지 않고 LLM 분할로 일관된 굵기를 확보한다(CONTEXT.md).
LLM 은 LLMClient 포트의 구조화 출력으로 (title, start_sec) 경계만 돌려주고,
index·end_sec 부여 + 검증은 도메인 chapters_from_boundaries 가 맡는다.
LLM 호출 실패는 전파, 빈 결과는 도메인이 NoChaptersError 로 throw (fallback 없음).
"""

from pydantic import BaseModel

from domain.chapter_split import chapters_from_boundaries
from domain.models import Chapter, ChapterBoundary, Segment
from ports.llm_client import LLMClient, Message


class _LlmChapter(BaseModel):
    title: str
    start_sec: int


class _LlmChapters(BaseModel):
    chapters: list[_LlmChapter]


_SYSTEM_PROMPT = (
    "당신은 영상 자막을 의미 단위 Chapter 로 나누는 도우미입니다. "
    "주제가 전환되는 지점을 기준으로 너무 잘지도 굵지도 않게 나누고, "
    "각 Chapter 의 시작 시각(start_sec, 초 단위 정수)과 한국어 제목을 정하세요. "
    "첫 Chapter 는 0초에서 시작합니다."
)


def split_chapters(duration_sec: int, segments: list[Segment], llm: LLMClient) -> list[Chapter]:
    """자막을 LLM 으로 분할해 Chapter 목록을 만든다 (Stage 2)."""
    messages = _build_messages(duration_sec, segments)
    result = llm.complete(messages, _LlmChapters)
    boundaries = [ChapterBoundary(c.title, c.start_sec) for c in result.chapters]
    return chapters_from_boundaries(boundaries, duration_sec)


def _build_messages(duration_sec: int, segments: list[Segment]) -> list[Message]:
    transcript = "\n".join(f"[{s.start_sec}] {s.text}" for s in segments)
    user = f"영상 길이: {duration_sec}초\n\n자막:\n{transcript}"
    return [Message("system", _SYSTEM_PROMPT), Message("user", user)]

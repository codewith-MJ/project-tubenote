"""chapter_split (Stage 2): 자막을 LLM 에 넘겨 의미 단위 Chapter 로 분할.

native 목차·시간 윈도우 fallback 을 두지 않고 LLM 분할로 일관된 굵기를 확보한다(CONTEXT.md).
LLM 은 LLMClient 포트의 구조화 출력으로 (title, start_sec) 경계만 돌려주고,
index·end_sec 부여 + 검증은 도메인 chapters_from_boundaries 가 맡는다.
LLM 호출 실패는 전파, 빈 결과는 도메인이 NoChaptersError 로 throw (fallback 없음).
"""

from langsmith import traceable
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
    "당신은 영상 자막을 보고, 시청자가 내용을 정리할 노트의 뼈대(목차)가 될 Chapter 로 "
    "나누는 도우미입니다. 목차의 목적은 영상의 핵심 흐름을 한눈에 보여주고, 각 부분의 노트가 "
    "걸릴 자리를 잡아 주는 것입니다.\n"
    "다음을 따르세요.\n"
    "- 나중에 노트의 한 절(section)이 될 만한 의미 있는 주제 단위로 묶으세요. 개별 사례·예시·"
    "나열 항목 하나하나를 별도 Chapter 로 쪼개지 말고, 같은 주제를 이루면 하나로 묶으세요.\n"
    "- Chapter 개수를 미리 정하지 마세요. 영상 길이와 내용 전개에 따라 자연스럽게 정하되, "
    "짧은 영상은 적게, 길고 내용이 풍부한 영상은 더 많이 두세요.\n"
    "- 한 Chapter 가 서로 다른 독립 주제를 여럿 담을 만큼 길어지면 나누세요.\n"
    "- 각 Chapter 에는 그 구간을 대표하는 구체적인 한국어 제목을 붙이세요.\n"
    "첫 Chapter 는 0초에서 시작하며, 각 시작 시각(start_sec)은 초 단위 정수입니다."
)


@traceable(name="chapter_split")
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

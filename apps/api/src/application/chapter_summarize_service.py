"""chapter_summarize (Stage 4): Chapter 별 자막을 LLM 으로 요약해 SummaryChunk 를 만든다.

이 요약은 retrieval 전용이다(CONTEXT.md chapter_summarize) — overview Route 가 종합 질문에
답하기 위해 검색하는 재료. 영상 없이 학습 가능한 서술형 노트는 Phase 3 note_init 가 별도로 담당한다.

Chapter 1개 = LLM 1회 호출. 구간 Segment 가 없는 Chapter 는 요약할 내용이 없어 건너뛴다.
anchor 정렬을 위해 SummaryChunk 의 start_sec/end_sec 는 Chapter 경계를 그대로 쓴다.
LLM 호출 실패는 fallback 없이 전파한다(Stage 단위 재시도로 흡수).
"""

from langsmith import traceable
from pydantic import BaseModel

from domain.models import Chapter, Segment, SummaryChunk
from ports.llm_client import LLMClient, Message


class _LlmSummary(BaseModel):
    summary: str


_SYSTEM_PROMPT = (
    "당신은 영상 한 구간(Chapter)의 자막을 읽고, 그 구간의 핵심을 요약하는 도우미입니다.\n"
    '이 요약은 "이 영상 핵심 정리", "전체 요약" 같은 종합 질문에 답하기 위해 검색됩니다.\n'
    "다음을 따르세요.\n"
    "- 이 구간이 다룬 핵심 주장·개념·결론을 빠짐없이 담되, 군더더기 없이 간결하게 쓰세요.\n"
    "- 검색에 걸리도록 핵심 키워드(용어·고유명사·수치)를 요약 안에 자연스럽게 포함하세요.\n"
    "- 자막에 없는 내용을 지어내지 마세요. 본문에 등장한 내용만 요약하세요.\n"
    "- 인사말·구독 요청 같은 비핵심 잡담은 제외하세요.\n"
    "- 요약은 자막과 같은 언어로 쓰세요. 번역하지 마세요."
)


@traceable(name="chapter_summarize")
def summarize_chapters(
    video_id: str,
    chapters: list[Chapter],
    segments: list[Segment],
    llm: LLMClient,
) -> list[SummaryChunk]:
    """Chapter 별로 구간 자막을 LLM 으로 요약해 SummaryChunk 목록을 만든다 (Stage 4)."""
    summaries: list[SummaryChunk] = []
    for chapter in chapters:
        in_chapter = _segments_in_chapter(chapter, segments)
        if not in_chapter:
            continue  # 요약할 자막이 없는 구간은 건너뜀 (실패 아님)
        result = llm.complete(_build_messages(chapter, in_chapter), _LlmSummary)
        summaries.append(_make_summary_chunk(video_id, chapter, result.summary))
    return summaries


def _segments_in_chapter(chapter: Chapter, segments: list[Segment]) -> list[Segment]:
    """Chapter 구간 안의 Segment 들 (chunking.py 와 동일 필터 — 같은 집합을 덮어야 함)."""
    return sorted(
        (s for s in segments if chapter.start_sec <= s.start_sec < chapter.end_sec),
        key=lambda s: s.start_sec,
    )


def _build_messages(chapter: Chapter, segments: list[Segment]) -> list[Message]:
    transcript = "\n".join(s.text for s in segments)
    user = (
        f"Chapter 제목: {chapter.title}\n"
        f"구간: {chapter.start_sec}~{chapter.end_sec}초\n\n"
        f"자막:\n{transcript}"
    )
    return [Message("system", _SYSTEM_PROMPT), Message("user", user)]


def _make_summary_chunk(video_id: str, chapter: Chapter, summary: str) -> SummaryChunk:
    return SummaryChunk(
        chunk_id=f"{video_id}:summary:{chapter.chapter_index}",
        video_id=video_id,
        chapter_index=chapter.chapter_index,
        start_sec=chapter.start_sec,
        end_sec=chapter.end_sec,
        text=summary,
    )

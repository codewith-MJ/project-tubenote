"""Segment[] + Chapter[] → Chunk[] 청킹 (도메인 모듈, 외부 의존 0, 순수 함수).

규칙 (CONTEXT.md / PRD 0001):
- 60초 윈도우 + 10초 overlap 으로 Segment 를 묶는다.
- Chapter 경계를 가로지르지 않는다 (Chapter 별로 독립 청킹).
- Segment 는 쪼개지 않는 원자 단위 — 60초보다 긴 Segment 는 통째로 단독 Chunk.
- 결정적 chunk_id = "{video_id}:caption:{chapter_index}:{offset}" (offset = Chapter 내 0-based 순번).
"""

from domain.models import Chapter, Chunk, Segment

WINDOW_SEC = 60
OVERLAP_SEC = 10


class MissingChaptersError(ValueError):
    """Segment 는 있는데 Chapter 가 없어 묶을 경계가 없을 때 발생.

    Chapter 가 비면 모든 Segment 가 어느 Chunk 에도 담기지 못하고 통째로 사라진다.
    chapter_split(단위 3) 이 최소 1개 Chapter 를 보장하므로 정상 흐름에선 발생하지 않는다.
    """


def chunk(video_id: str, segments: list[Segment], chapters: list[Chapter]) -> list[Chunk]:
    """Segment 들을 Chapter 경계 안에서 60초/10초-overlap Chunk 로 묶는다."""
    if not segments:
        return []
    if not chapters:
        raise MissingChaptersError(f"Chapter 없이 {len(segments)}개 Segment 를 청킹할 수 없음")

    chunks: list[Chunk] = []
    for chapter in chapters:
        in_chapter = sorted(
            (s for s in segments if chapter.start_sec <= s.start_sec < chapter.end_sec),
            key=lambda s: s.start_sec,
        )
        chunks.extend(_chunk_chapter(video_id, chapter, in_chapter))
    return chunks


def _chunk_chapter(video_id: str, chapter: Chapter, segments: list[Segment]) -> list[Chunk]:
    """단일 Chapter 내 Segment 들을 윈도우+overlap 으로 묶는다 (Segment 정렬 가정)."""
    chunks: list[Chunk] = []
    total = len(segments)
    start = 0
    offset = 0
    while start < total:
        end = _window_end(segments, start, total)
        members = segments[start:end]
        chunks.append(_make_chunk(video_id, chapter.chapter_index, offset, members))
        offset += 1
        if end >= total:
            break
        start = _next_start(segments, start, end)
    return chunks


def _window_end(segments: list[Segment], start: int, total: int) -> int:
    """start 부터 60초 윈도우에 담을 수 있는 Segment 의 끝 인덱스(exclusive).

    최소 1개(segments[start])는 항상 포함 — 긴 Segment 단독 Chunk 보장.
    """
    window_start = segments[start].start_sec
    end = start + 1
    while end < total and segments[end].end_sec - window_start <= WINDOW_SEC:
        end += 1
    return end


def _next_start(segments: list[Segment], start: int, end: int) -> int:
    """다음 Chunk 시작 인덱스: 직전 Chunk 끝-10초 지점을 포함하는 가장 이른 Segment.

    항상 start 보다 크게 진행한다 (무한 루프 방지).
    """
    overlap_target = segments[end - 1].end_sec - OVERLAP_SEC
    next_start = end
    cursor = end - 1
    while cursor > start and segments[cursor].start_sec >= overlap_target:
        next_start = cursor
        cursor -= 1
    return next_start


def _make_chunk(video_id: str, chapter_index: int, offset: int, members: list[Segment]) -> Chunk:
    return Chunk(
        chunk_id=f"{video_id}:caption:{chapter_index}:{offset}",
        video_id=video_id,
        chapter_index=chapter_index,
        start_sec=members[0].start_sec,
        end_sec=members[-1].end_sec,
        text=" ".join(s.text for s in members),
        segments=tuple(members),
    )

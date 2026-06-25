"""chunking 도메인 모듈 테스트 (외부 의존 0, 순수 함수).

청킹 규칙: 자막 줄(Segment)을 60초 윈도우로 묶되 10초 overlap, Chapter 경계 미넘김,
결정적 chunk_id = "{video_id}:caption:{chapter_index}:{offset}".
"""

import pytest

from domain.chunking import MissingChaptersError, chunk
from domain.models import Chapter, Chunk, Segment

VIDEO_ID = "dQw4w9WgXcQ"


def _segments(count: int, step: int = 5, start: int = 0) -> list[Segment]:
    """start 초부터 step 초 간격으로 count 개의 연속 Segment 생성."""
    return [
        Segment(start_sec=start + i * step, end_sec=start + (i + 1) * step, text=f"line{i}")
        for i in range(count)
    ]


def test_empty_segments_returns_empty() -> None:
    assert chunk(VIDEO_ID, [], []) == []
    assert chunk(VIDEO_ID, [], [Chapter(0, "intro", 0, 120)]) == []


def test_segments_without_chapters_raises() -> None:
    """자막은 있는데 묶을 Chapter 경계가 없으면 자막이 통째로 사라진다 → 명시적 에러."""
    with pytest.raises(MissingChaptersError):
        chunk(VIDEO_ID, _segments(10), [])


def test_chunk_ids_are_sequential_and_well_formed() -> None:
    chapter = Chapter(0, "intro", 0, 120)
    chunks = chunk(VIDEO_ID, _segments(24), [chapter])

    assert len(chunks) >= 2
    assert all(isinstance(c, Chunk) for c in chunks)
    for offset, c in enumerate(chunks):
        assert c.chunk_id == f"{VIDEO_ID}:caption:0:{offset}"
        assert c.video_id == VIDEO_ID
        assert c.chapter_index == 0


def test_chunk_window_spans_about_60_seconds() -> None:
    """긴 Segment가 없는 한 각 청크 길이는 60초를 넘지 않는다."""
    chapter = Chapter(0, "intro", 0, 300)
    chunks = chunk(VIDEO_ID, _segments(60), [chapter])

    for c in chunks:
        assert c.end_sec - c.start_sec <= 60
    # text 는 포함 segment 텍스트를 이어붙인 것
    assert all(c.text for c in chunks)


def test_consecutive_chunks_overlap() -> None:
    """연속 청크는 직전 청크 끝-10초 지점부터 다시 시작 → 자막 줄을 공유한다."""
    chapter = Chapter(0, "intro", 0, 300)
    chunks = chunk(VIDEO_ID, _segments(60), [chapter])

    assert len(chunks) >= 2
    first, second = chunks[0], chunks[1]
    shared = set(first.segments) & set(second.segments)
    assert shared, "연속 청크가 overlap 구간의 Segment 를 공유해야 한다"
    # overlap 은 약 10초 — 두 번째 청크는 첫 청크 끝보다 앞에서 시작
    assert second.start_sec < first.end_sec


def test_chunks_do_not_cross_chapter_boundary() -> None:
    chapters = [Chapter(0, "intro", 0, 60), Chapter(1, "body", 60, 120)]
    chunks = chunk(VIDEO_ID, _segments(24), chapters)

    assert {c.chapter_index for c in chunks} == {0, 1}
    for c in chunks:
        bound = chapters[c.chapter_index]
        for seg in c.segments:
            assert bound.start_sec <= seg.start_sec < bound.end_sec
    # 한 청크의 모든 Segment 는 동일 Chapter 에 속한다 (chapter_index 가 그것을 보장)


def test_segment_longer_than_window_becomes_single_chunk() -> None:
    """60초보다 긴 자막 줄은 쪼개지 않고 통째로 한 청크가 된다."""
    long_seg = Segment(start_sec=0, end_sec=90, text="아주 긴 자동생성 자막 한 줄")
    tail = _segments(4, step=5, start=90)  # 90~110
    chapter = Chapter(0, "intro", 0, 120)

    chunks = chunk(VIDEO_ID, [long_seg, *tail], [chapter])

    assert chunks[0].segments == (long_seg,)
    assert chunks[0].end_sec - chunks[0].start_sec == 90
    assert len(chunks) >= 2  # 긴 segment 단독 청크 + 나머지


def test_chunk_ids_are_deterministic() -> None:
    chapters = [Chapter(0, "intro", 0, 60), Chapter(1, "body", 60, 120)]
    segments = _segments(24)

    first = chunk(VIDEO_ID, segments, chapters)
    second = chunk(VIDEO_ID, segments, chapters)

    assert [c.chunk_id for c in first] == [c.chunk_id for c in second]
    assert first == second

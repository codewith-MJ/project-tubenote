"""chapter_split 도메인 모듈 테스트 (외부 의존 0, 순수 함수).

LLM이 돌려준 (title, start_sec) 경계 목록을 받아 index·end_sec 부여 + 검증하는
chapters_from_boundaries 의 결정성·경계 처리를 검증한다. LLM 호출 자체는 application 책임.
"""

import pytest

from domain.chapter_split import NoChaptersError, chapters_from_boundaries
from domain.models import Chapter, ChapterBoundary

DURATION = 600


def test_single_boundary_covers_whole_video() -> None:
    chapters = chapters_from_boundaries([ChapterBoundary("intro", 0)], DURATION)
    assert chapters == [Chapter(chapter_index=0, title="intro", start_sec=0, end_sec=DURATION)]


def test_multiple_boundaries_get_index_and_end_sec() -> None:
    boundaries = [
        ChapterBoundary("intro", 0),
        ChapterBoundary("body", 120),
        ChapterBoundary("outro", 500),
    ]
    chapters = chapters_from_boundaries(boundaries, DURATION)
    assert chapters == [
        Chapter(0, "intro", 0, 120),
        Chapter(1, "body", 120, 500),
        Chapter(2, "outro", 500, DURATION),
    ]


def test_unsorted_boundaries_are_sorted_by_start() -> None:
    boundaries = [ChapterBoundary("body", 120), ChapterBoundary("intro", 0)]
    chapters = chapters_from_boundaries(boundaries, DURATION)
    assert [c.title for c in chapters] == ["intro", "body"]
    assert [(c.start_sec, c.end_sec) for c in chapters] == [(0, 120), (120, DURATION)]


def test_first_chapter_start_is_clamped_to_zero() -> None:
    """LLM이 첫 챕터를 0이 아닌 지점에서 시작해도 영상 머리부터 빈틈 없이 덮는다."""
    boundaries = [ChapterBoundary("a", 30), ChapterBoundary("b", 120)]
    chapters = chapters_from_boundaries(boundaries, DURATION)
    assert chapters[0].start_sec == 0
    assert chapters == [Chapter(0, "a", 0, 120), Chapter(1, "b", 120, DURATION)]


def test_boundary_outside_duration_is_dropped() -> None:
    boundaries = [ChapterBoundary("a", 0), ChapterBoundary("noise", 700)]
    chapters = chapters_from_boundaries(boundaries, DURATION)
    assert chapters == [Chapter(0, "a", 0, DURATION)]


def test_duplicate_starts_are_deduped() -> None:
    boundaries = [
        ChapterBoundary("a", 0),
        ChapterBoundary("dup", 0),
        ChapterBoundary("c", 300),
    ]
    chapters = chapters_from_boundaries(boundaries, DURATION)
    assert chapters == [Chapter(0, "a", 0, 300), Chapter(1, "c", 300, DURATION)]


def test_empty_boundaries_raises() -> None:
    with pytest.raises(NoChaptersError):
        chapters_from_boundaries([], DURATION)


def test_all_boundaries_out_of_range_raises() -> None:
    with pytest.raises(NoChaptersError):
        chapters_from_boundaries([ChapterBoundary("noise", 700)], DURATION)


def test_is_deterministic() -> None:
    boundaries = [ChapterBoundary("body", 120), ChapterBoundary("intro", 0)]
    assert chapters_from_boundaries(boundaries, DURATION) == chapters_from_boundaries(
        boundaries, DURATION
    )

"""ChapterBoundary[] → Chapter[] (도메인 모듈, 외부 의존 0, 순수 함수).

LLM 이 돌려준 (title, start_sec) 경계 목록에 index·end_sec 를 부여하고 검증한다.
규칙 (CONTEXT.md / PRD 0001):
- start_sec 오름차순 정렬 후 0-based chapter_index 부여.
- end_sec[i] = 다음 챕터 start_sec, 마지막 챕터 end_sec = duration_sec.
- 첫 챕터 start_sec 은 0 으로 보정 (영상 머리부터 빈틈 없이 덮음).
- duration 밖(start_sec >= duration_sec) 경계·중복 start 는 제거.
- 정제 후 최소 1개 Chapter 를 보장 (chunking 단위가 이를 전제로 함). 비면 명시적 throw.
"""

from domain.models import Chapter, ChapterBoundary


class NoChaptersError(ValueError):
    """유효한 Chapter 경계가 하나도 없어 영상을 분할할 수 없음.

    LLM 이 빈 결과를 주거나 모든 경계가 duration 밖일 때 발생. 무작정 시간 윈도우로
    가르는 fallback 을 두지 않으므로(PRD 0001 Stage 2), 이 경우 인덱싱은 명시적으로 실패한다.
    """


def chapters_from_boundaries(boundaries: list[ChapterBoundary], duration_sec: int) -> list[Chapter]:
    """경계 목록을 index·end_sec 가 채워진 Chapter 목록으로 정규화한다."""
    starts = _clean_starts(boundaries, duration_sec)
    if not starts:
        raise NoChaptersError(
            f"duration={duration_sec}s 안에 유효한 Chapter 경계가 없음 "
            f"(입력 {len(boundaries)}개)"
        )

    chapters: list[Chapter] = []
    for index, boundary in enumerate(starts):
        start = 0 if index == 0 else boundary.start_sec  # 첫 챕터는 0 으로 보정
        end = starts[index + 1].start_sec if index + 1 < len(starts) else duration_sec
        chapters.append(
            Chapter(chapter_index=index, title=boundary.title, start_sec=start, end_sec=end)
        )
    return chapters


def _clean_starts(boundaries: list[ChapterBoundary], duration_sec: int) -> list[ChapterBoundary]:
    """정렬 + duration 밖 제거 + 같은 start 중복 제거 (먼저 온 것 유지)."""
    cleaned: list[ChapterBoundary] = []
    seen: set[int] = set()
    for boundary in sorted(boundaries, key=lambda b: b.start_sec):
        if boundary.start_sec >= duration_sec or boundary.start_sec in seen:
            continue
        seen.add(boundary.start_sec)
        cleaned.append(boundary)
    return cleaned

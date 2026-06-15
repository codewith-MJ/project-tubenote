"""인덱싱 도메인 모델 (외부 의존 0).

타임스탬프는 모두 초 단위 정수 (루트 CLAUDE.md §6.2). UI 표시 시점에만 [mm:ss] 포맷팅.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Segment:
    """YouTube 자막 줄 1개. 가장 원자적인 시간 단위 (Citation·영상 점프 정밀도 기준)."""

    start_sec: int
    end_sec: int
    text: str


@dataclass(frozen=True)
class Chapter:
    """영상의 의미 단위 목차. Chunk N개의 상위 그룹. chapter_index 는 영상 내 0-based 순번."""

    chapter_index: int
    title: str
    start_sec: int
    end_sec: int


@dataclass(frozen=True)
class ChapterBoundary:
    """Chapter 시작 지점 1개 (제목 + 시작초). end_sec·chapter_index 는 아직 미정.

    LLM 분할 결과·기타 출처를 chapters_from_boundaries 로 모으기 위한 중간 값.
    """

    title: str
    start_sec: int


@dataclass(frozen=True)
class Chunk:
    """검색·임베딩 단위. Segment N개를 시간 윈도우로 묶은 것.

    segments 는 Anchor 정밀도 확보용 원본 Segment 묶음 (frozen 이라 tuple).
    """

    chunk_id: str
    video_id: str
    chapter_index: int
    start_sec: int
    end_sec: int
    text: str
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class SummaryChunk:
    """Chapter 1개를 요약한 검색 단위 (source="summary"). 원본 Segment 묶음이 없다.

    Anchor 는 Chapter 시작(start_sec). chunk_id 가 결정적이라 재인덱싱 시 upsert 멱등.
    학습 노트(Phase 3 note_init)와 달리 retrieval 최적화용 요약이다.
    """

    chunk_id: str
    video_id: str
    chapter_index: int
    start_sec: int
    end_sec: int
    text: str

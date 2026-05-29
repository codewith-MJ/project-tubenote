"""도메인 모델 계약 테스트 (외부 의존 0).

Segment·Chapter·Chunk 는 frozen dataclass — 인덱싱 결과의 불변성·결정성을 위해
생성 후 변경 불가해야 한다.
"""

import dataclasses

import pytest

from domain.models import Chapter, Chunk, Segment


def test_models_expose_expected_fields() -> None:
    segment = Segment(start_sec=0, end_sec=5, text="line")
    chapter = Chapter(chapter_index=0, title="intro", start_sec=0, end_sec=60)
    chunk = Chunk(
        chunk_id="vid:caption:0:0",
        video_id="vid",
        chapter_index=0,
        start_sec=0,
        end_sec=5,
        text="line",
        segments=(segment,),
    )

    assert (segment.start_sec, segment.end_sec, segment.text) == (0, 5, "line")
    assert (chapter.chapter_index, chapter.title) == (0, "intro")
    assert chunk.segments == (segment,)


@pytest.mark.parametrize(
    "model",
    [
        Segment(start_sec=0, end_sec=5, text="line"),
        Chapter(chapter_index=0, title="intro", start_sec=0, end_sec=60),
    ],
)
def test_models_are_frozen(model: object) -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        model.start_sec = 99  # type: ignore[misc]

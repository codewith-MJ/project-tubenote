"""IndexingPipeline (Stage 1~3) 테스트 — 모든 포트는 fake.

검증 대상:
- 성공 경로의 JobStore 상태 전이 순서·ChapterStore 적재·임시 완료(job 만 completed)
- 임시 완료 시 video.indexed_at 미기록(completed 이벤트 indexed_at=None)
- ProgressPublisher 이벤트 시퀀스(stage_started/stage_completed 3쌍 → completed)
- 자막 없음(no_transcript)·목차 없음(chapter_split_failed) 실패 분기와 부분 실패 시 미적재(멱등)
- 사용자 노출 error.message 에 video_id 가 새지 않음
"""

import pytest

from application.indexing_pipeline import (
    ERROR_CHAPTER_SPLIT_FAILED,
    ERROR_NO_TRANSCRIPT,
    STAGE_CHAPTER_SPLIT,
    STAGE_CHUNKING,
    STAGE_TRANSCRIPT_FETCH,
    TOTAL_STAGES,
    run_indexing,
)
from domain.models import Segment
from ports.progress_publisher import ProgressEvent
from ports.transcript_source import NoTranscriptError, Transcript

VIDEO_ID = "dQw4w9WgXcQ"
JOB_ID = "job-1"
DURATION_SEC = 120


class _FakeTranscriptSource:
    def __init__(self, transcript: Transcript | None = None, raises: Exception | None = None):
        self._transcript = transcript
        self._raises = raises

    def fetch_transcript(self, video_id: str) -> Transcript:
        if self._raises is not None:
            raise self._raises
        assert self._transcript is not None
        return self._transcript


class _FakeLLM:
    """split_chapters 가 넘기는 schema(_ChapterList)로 chapters 초안을 돌려준다."""

    def __init__(self, chapters: list[dict] | None):
        self._chapters = chapters

    def complete(self, messages, schema=None):
        return schema(chapters=self._chapters or [])


class _FakeChapterStore:
    def __init__(self) -> None:
        self.insert_all_calls: list[tuple[str, list]] = []

    def insert_all(self, video_id: str, chapters: list) -> None:
        self.insert_all_calls.append((video_id, chapters))


class _FakeJobStore:
    def __init__(self) -> None:
        self.start_stage_calls: list[tuple[str, str, int]] = []
        self.completed: list[str] = []
        self.failed: list[tuple[str, str, str, bool]] = []

    def start_stage(self, job_id: str, stage: str, stage_index: int) -> None:
        self.start_stage_calls.append((job_id, stage, stage_index))

    def mark_completed(self, job_id: str) -> None:
        self.completed.append(job_id)

    def mark_failed(self, job_id: str, error_code: str, message: str, retryable: bool) -> None:
        self.failed.append((job_id, error_code, message, retryable))


class _FakePublisher:
    def __init__(self) -> None:
        self.events: list[tuple[str, ProgressEvent]] = []

    def publish(self, job_id: str, event: ProgressEvent) -> None:
        self.events.append((job_id, event))

    @property
    def event_names(self) -> list[str]:
        return [e.event for _, e in self.events]


def _segments() -> list[Segment]:
    # 0~120초에 걸친 자막 — chapter 2개(0-60, 60-120) 안에서 chunk 가 생긴다.
    return [Segment(start_sec=s, end_sec=s + 5, text=f"seg{s}") for s in range(0, 120, 15)]


def _run(
    *,
    transcript_source,
    llm,
    chapter_store,
    job_store,
    publisher,
):
    run_indexing(
        JOB_ID,
        VIDEO_ID,
        DURATION_SEC,
        transcript_source=transcript_source,
        llm=llm,
        chapter_store=chapter_store,
        job_store=job_store,
        progress=publisher,
    )


def _happy_deps():
    return {
        "transcript_source": _FakeTranscriptSource(Transcript(kind="manual", segments=_segments())),
        "llm": _FakeLLM([{"title": "Intro", "start_sec": 0}, {"title": "Body", "start_sec": 60}]),
        "chapter_store": _FakeChapterStore(),
        "job_store": _FakeJobStore(),
        "publisher": _FakePublisher(),
    }


def test_happy_path_stage_transitions():
    deps = _happy_deps()
    _run(**deps)

    assert deps["job_store"].start_stage_calls == [
        (JOB_ID, STAGE_TRANSCRIPT_FETCH, 1),
        (JOB_ID, STAGE_CHAPTER_SPLIT, 2),
        (JOB_ID, STAGE_CHUNKING, 3),
    ]
    assert len(deps["chapter_store"].insert_all_calls) == 1
    assert deps["chapter_store"].insert_all_calls[0][0] == VIDEO_ID
    assert deps["job_store"].completed == [JOB_ID]
    assert deps["job_store"].failed == []


def test_happy_path_event_sequence():
    deps = _happy_deps()
    _run(**deps)

    assert deps["publisher"].event_names == [
        "stage_started",
        "stage_completed",
        "stage_started",
        "stage_completed",
        "stage_started",
        "stage_completed",
        "completed",
    ]
    first = deps["publisher"].events[0][1]
    assert first.data == {
        "stage": STAGE_TRANSCRIPT_FETCH,
        "stage_index": 1,
        "total_stages": TOTAL_STAGES,
    }
    completed = deps["publisher"].events[-1][1]
    assert completed.data["job_id"] == JOB_ID
    # 임시 완료: 임베딩 전이라 영상은 아직 indexed 아님 → indexed_at=None (#6 에서 채움)
    assert completed.data["indexed_at"] is None


@pytest.mark.parametrize(
    "transcript_source",
    [
        _FakeTranscriptSource(Transcript(kind="manual", segments=[])),
        _FakeTranscriptSource(raises=NoTranscriptError(VIDEO_ID)),
    ],
)
def test_no_transcript_marks_failed(transcript_source):
    deps = _happy_deps()
    deps["transcript_source"] = transcript_source
    _run(**deps)

    assert deps["job_store"].failed == [
        (JOB_ID, ERROR_NO_TRANSCRIPT, deps["job_store"].failed[0][2], False)
    ]
    # 부분 실패: chapter 미적재·미완료 — 멱등(중복 row 없음)
    assert deps["chapter_store"].insert_all_calls == []
    assert deps["job_store"].completed == []
    assert deps["job_store"].start_stage_calls == [(JOB_ID, STAGE_TRANSCRIPT_FETCH, 1)]

    error = deps["publisher"].events[-1][1]
    assert error.event == "error"
    assert error.data["error_code"] == ERROR_NO_TRANSCRIPT
    assert error.data["retryable"] is False


def test_no_chapters_marks_failed():
    deps = _happy_deps()
    deps["llm"] = _FakeLLM([])  # LLM 이 목차를 못 만듦 → NoChaptersError
    _run(**deps)

    assert deps["job_store"].failed[0][:2] == (JOB_ID, ERROR_CHAPTER_SPLIT_FAILED)
    assert deps["chapter_store"].insert_all_calls == []
    assert deps["job_store"].completed == []
    # chunking(stage 3) 진입 안 함
    assert (JOB_ID, STAGE_CHUNKING, 3) not in deps["job_store"].start_stage_calls
    assert deps["publisher"].event_names[-1] == "error"


def test_error_message_does_not_leak_video_id():
    deps = _happy_deps()
    deps["transcript_source"] = _FakeTranscriptSource(Transcript(kind="manual", segments=[]))
    _run(**deps)

    error = deps["publisher"].events[-1][1]
    assert VIDEO_ID not in str(error.data["message"])

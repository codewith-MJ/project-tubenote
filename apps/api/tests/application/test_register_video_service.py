"""RegisterVideoService 단위 테스트 — fake 어댑터로 3-state·길이제한·동시충돌 검증 (DB 무지)."""

from datetime import UTC, datetime

import pytest

from application.register_video_service import (
    MAX_DURATION_SEC,
    RegisterVideoService,
    VideoTooLongError,
)
from domain.url_parsing import InvalidYouTubeUrlError
from ports.job_store import ActiveJobExists, IndexingJob
from ports.transcript_source import VideoMetadata
from ports.video_store import Video

USER_ID = "user-1"
VIDEO_URL = "https://youtu.be/dQw4w9WgXcQ"
VIDEO_ID = "dQw4w9WgXcQ"


class FakeVideoStore:
    def __init__(self, videos: dict[str, Video] | None = None) -> None:
        self._videos = dict(videos or {})
        self.created: list[Video] = []

    def get(self, video_id: str) -> Video | None:
        return self._videos.get(video_id)

    def create(self, video_id: str, title: str, duration_sec: int) -> None:
        video = Video(video_id, title, duration_sec, indexed_at=None)
        self._videos[video_id] = video
        self.created.append(video)


class FakeJobStore:
    def __init__(
        self,
        running: IndexingJob | None = None,
        *,
        conflict_job: IndexingJob | None = None,
    ) -> None:
        self._running = running
        # conflict_job 가 있으면 create 가 ActiveJobExists 를 던지고, 그 job 을 진행 중으로 노출.
        # 최초 find → None, create → 충돌, 재조회 → conflict_job 순으로 동시 등록 레이스를 모사.
        self._conflict_job = conflict_job
        self.created: list[IndexingJob] = []
        self.find_calls = 0

    def find_running_by_video(self, video_id: str) -> IndexingJob | None:
        self.find_calls += 1
        return self._running

    def create(self, user_id: str, video_id: str, total_stages: int) -> IndexingJob:
        if self._conflict_job is not None:
            self._running = self._conflict_job
            raise ActiveJobExists(video_id)
        job = IndexingJob(
            job_id=f"job-{video_id}",
            video_id=video_id,
            user_id=user_id,
            status="pending",
        )
        self.created.append(job)
        return job


class FakeLibraryStore:
    def __init__(self, existing: set[tuple[str, str]] | None = None) -> None:
        self._existing = set(existing or ())
        self.added: list[tuple[str, str]] = []

    def add(self, user_id: str, video_id: str) -> bool:
        self.added.append((user_id, video_id))
        key = (user_id, video_id)
        if key in self._existing:
            return False  # 이미 보유 → newly_added=False
        self._existing.add(key)
        return True


class FakeTranscriptSource:
    def __init__(self, metadata: VideoMetadata) -> None:
        self._metadata = metadata
        self.fetch_calls = 0

    def fetch_metadata(self, video_id: str) -> VideoMetadata:
        self.fetch_calls += 1
        return self._metadata


def _build(
    videos: FakeVideoStore,
    jobs: FakeJobStore,
    library: FakeLibraryStore,
    transcripts: FakeTranscriptSource,
) -> RegisterVideoService:
    return RegisterVideoService(
        video_store=videos,
        job_store=jobs,
        library_store=library,
        transcript_source=transcripts,
    )


def test_new_video_creates_job_and_adds_to_library() -> None:
    videos = FakeVideoStore()
    jobs = FakeJobStore()
    library = FakeLibraryStore()
    transcripts = FakeTranscriptSource(VideoMetadata("제목", 600))

    result = _build(videos, jobs, library, transcripts).register(USER_ID, VIDEO_URL)

    assert result.video_id == VIDEO_ID
    assert result.already_indexed is False
    assert result.already_indexing is False
    assert result.newly_added is True
    assert result.job_id == f"job-{VIDEO_ID}"
    assert transcripts.fetch_calls == 1
    assert len(videos.created) == 1
    assert len(jobs.created) == 1
    assert (USER_ID, VIDEO_ID) in library.added


def test_already_indexed_returns_completed_shape_without_new_job() -> None:
    indexed = Video(VIDEO_ID, "제목", 600, indexed_at=datetime(2026, 5, 1, tzinfo=UTC))
    videos = FakeVideoStore({VIDEO_ID: indexed})
    jobs = FakeJobStore()
    library = FakeLibraryStore()
    transcripts = FakeTranscriptSource(VideoMetadata("제목", 600))

    result = _build(videos, jobs, library, transcripts).register(USER_ID, VIDEO_URL)

    assert result.already_indexed is True
    assert result.already_indexing is False
    assert result.newly_added is True
    assert result.job_id is None
    assert transcripts.fetch_calls == 0
    assert jobs.created == []
    assert (USER_ID, VIDEO_ID) in library.added


def test_indexing_in_progress_shares_existing_job() -> None:
    unindexed = Video(VIDEO_ID, "제목", 600, indexed_at=None)
    videos = FakeVideoStore({VIDEO_ID: unindexed})
    running = IndexingJob("job-existing", VIDEO_ID, "other-user", "running")
    jobs = FakeJobStore(running=running)
    library = FakeLibraryStore()
    transcripts = FakeTranscriptSource(VideoMetadata("제목", 600))

    result = _build(videos, jobs, library, transcripts).register(USER_ID, VIDEO_URL)

    assert result.already_indexing is True
    assert result.already_indexed is False
    assert result.newly_added is True
    assert result.job_id == "job-existing"
    assert jobs.created == []
    assert transcripts.fetch_calls == 0
    assert (USER_ID, VIDEO_ID) in library.added


def test_video_too_long_is_rejected_without_side_effects() -> None:
    videos = FakeVideoStore()
    jobs = FakeJobStore()
    library = FakeLibraryStore()
    transcripts = FakeTranscriptSource(VideoMetadata("긴 영상", MAX_DURATION_SEC + 1))

    with pytest.raises(VideoTooLongError):
        _build(videos, jobs, library, transcripts).register(USER_ID, VIDEO_URL)

    assert videos.created == []
    assert jobs.created == []
    assert library.added == []


def test_video_at_exact_limit_is_accepted() -> None:
    videos = FakeVideoStore()
    jobs = FakeJobStore()
    library = FakeLibraryStore()
    transcripts = FakeTranscriptSource(VideoMetadata("딱 90분", MAX_DURATION_SEC))

    result = _build(videos, jobs, library, transcripts).register(USER_ID, VIDEO_URL)

    assert result.already_indexed is False
    assert result.already_indexing is False
    assert len(videos.created) == 1


def test_concurrent_conflict_converts_to_indexing_in_progress() -> None:
    videos = FakeVideoStore()
    conflict = IndexingJob("job-winner", VIDEO_ID, "other-user", "running")
    jobs = FakeJobStore(conflict_job=conflict)
    library = FakeLibraryStore()
    transcripts = FakeTranscriptSource(VideoMetadata("제목", 600))

    result = _build(videos, jobs, library, transcripts).register(USER_ID, VIDEO_URL)

    assert result.already_indexing is True
    assert result.already_indexed is False
    assert result.job_id == "job-winner"
    assert jobs.created == []
    assert jobs.find_calls == 2  # 최초 None + 충돌 후 재조회
    assert (USER_ID, VIDEO_ID) in library.added


def test_invalid_url_propagates_without_side_effects() -> None:
    videos = FakeVideoStore()
    jobs = FakeJobStore()
    library = FakeLibraryStore()
    transcripts = FakeTranscriptSource(VideoMetadata("제목", 600))

    with pytest.raises(InvalidYouTubeUrlError):
        _build(videos, jobs, library, transcripts).register(USER_ID, "https://vimeo.com/123")

    assert videos.created == []
    assert jobs.created == []
    assert library.added == []


def test_reindex_after_failure_creates_new_job_without_refetch() -> None:
    unindexed = Video(VIDEO_ID, "제목", 600, indexed_at=None)
    videos = FakeVideoStore({VIDEO_ID: unindexed})
    jobs = FakeJobStore()
    library = FakeLibraryStore()
    transcripts = FakeTranscriptSource(VideoMetadata("제목", 600))

    result = _build(videos, jobs, library, transcripts).register(USER_ID, VIDEO_URL)

    assert result.already_indexed is False
    assert result.already_indexing is False
    assert result.job_id == f"job-{VIDEO_ID}"
    assert transcripts.fetch_calls == 0  # video 이미 존재 → 메타 재fetch 안 함
    assert videos.created == []  # video 재생성 안 함
    assert len(jobs.created) == 1
    assert (USER_ID, VIDEO_ID) in library.added


# --- 이미 보유한 영상 재등록 → newly_added=False (이슈 #27 토스트 분기 신호) --------


def test_already_held_video_already_indexed_marks_not_newly_added() -> None:
    indexed = Video(VIDEO_ID, "제목", 600, indexed_at=datetime(2026, 5, 1, tzinfo=UTC))
    videos = FakeVideoStore({VIDEO_ID: indexed})
    jobs = FakeJobStore()
    library = FakeLibraryStore(existing={(USER_ID, VIDEO_ID)})
    transcripts = FakeTranscriptSource(VideoMetadata("제목", 600))

    result = _build(videos, jobs, library, transcripts).register(USER_ID, VIDEO_URL)

    assert result.already_indexed is True
    assert result.newly_added is False


def test_already_held_video_indexing_in_progress_marks_not_newly_added() -> None:
    unindexed = Video(VIDEO_ID, "제목", 600, indexed_at=None)
    videos = FakeVideoStore({VIDEO_ID: unindexed})
    running = IndexingJob("job-existing", VIDEO_ID, "other-user", "running")
    jobs = FakeJobStore(running=running)
    library = FakeLibraryStore(existing={(USER_ID, VIDEO_ID)})
    transcripts = FakeTranscriptSource(VideoMetadata("제목", 600))

    result = _build(videos, jobs, library, transcripts).register(USER_ID, VIDEO_URL)

    assert result.already_indexing is True
    assert result.newly_added is False


def test_already_held_video_new_job_marks_not_newly_added() -> None:
    unindexed = Video(VIDEO_ID, "제목", 600, indexed_at=None)
    videos = FakeVideoStore({VIDEO_ID: unindexed})
    jobs = FakeJobStore()
    library = FakeLibraryStore(existing={(USER_ID, VIDEO_ID)})
    transcripts = FakeTranscriptSource(VideoMetadata("제목", 600))

    result = _build(videos, jobs, library, transcripts).register(USER_ID, VIDEO_URL)

    assert result.already_indexed is False
    assert result.already_indexing is False
    assert result.newly_added is False

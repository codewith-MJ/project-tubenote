"""POST /videos E2E — HTTP 매핑·인증 검증.

서비스(RegisterVideoService)의 3-state 분기·동시성 충돌 변환은 application·adapters
레이어에서 이미 검증됨. 이 파일은 라우터 책임(요청 파싱, 서비스 호출, 결과·예외 →
HTTP status·error envelope 매핑)만 검증한다.

FakeRegisterVideoService 를 dependency_overrides 로 주입해 DB·네트워크 없이 돈다.
"""

from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from api.dependencies import (
    get_chapter_store,
    get_indexing_worker,
    get_job_store,
    get_library_store,
    get_register_video_service,
    get_video_store,
)
from api.main import create_app
from application.register_video_service import RegisterResult, VideoTooLongError
from domain.models import Chapter
from domain.url_parsing import InvalidYouTubeUrlError
from ports.job_store import IndexingJob
from ports.library_store import LibraryItem
from ports.transcript_source import MetadataUnavailableError, PrivateVideoError
from ports.video_store import Video

VIDEO_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
VIDEO_ID = "dQw4w9WgXcQ"


class FakeRegisterVideoService:
    """테스트 더블 — 미리 설정된 결과 반환 또는 예외 raise."""

    def __init__(
        self, *, result: RegisterResult | None = None, exc: Exception | None = None
    ) -> None:
        self._result = result
        self._exc = exc
        self.calls: list[tuple[str, str]] = []

    def register(self, user_id: str, url: str) -> RegisterResult:
        self.calls.append((user_id, url))
        if self._exc is not None:
            raise self._exc
        assert self._result is not None, "result 또는 exc 중 하나는 설정돼야 함"
        return self._result


class FakeIndexingWorker:
    """워커 enqueue 기록용 — BackgroundTasks 가 호출하면 인자를 모은다."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def __call__(self, job_id: str, video_id: str) -> None:
        self.calls.append((job_id, video_id))


ClientBuilder = Callable[..., TestClient]


@pytest.fixture
def build_client() -> ClientBuilder:
    def _build(
        fake: FakeRegisterVideoService, worker: FakeIndexingWorker | None = None
    ) -> TestClient:
        app = create_app()
        app.dependency_overrides[get_register_video_service] = lambda: fake
        # 실제 워커(yt-dlp·OpenAI·DB)가 BackgroundTasks 로 도는 것을 막는다.
        app.dependency_overrides[get_indexing_worker] = lambda: worker or FakeIndexingWorker()
        return TestClient(app)

    return _build


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# --- 3-state 성공 응답 ------------------------------------------------------


def test_register_new_video_returns_201_with_new_job_id(
    build_client: ClientBuilder, token_factory: Callable[..., str]
) -> None:
    fake = FakeRegisterVideoService(
        result=RegisterResult(
            video_id=VIDEO_ID,
            job_id="job-1",
            already_indexed=False,
            already_indexing=False,
            newly_added=True,
        )
    )
    client = build_client(fake)

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory(sub="u1")))

    assert res.status_code == 201
    assert res.json() == {
        "video_id": VIDEO_ID,
        "job_id": "job-1",
        "already_indexed": False,
        "already_indexing": False,
        "newly_added": True,
    }
    assert fake.calls == [("u1", VIDEO_URL)]  # 인증된 user_id 가 서비스로 전달됨


def test_register_indexing_in_progress_returns_202_with_existing_job_id(
    build_client: ClientBuilder, token_factory: Callable[..., str]
) -> None:
    fake = FakeRegisterVideoService(
        result=RegisterResult(
            video_id=VIDEO_ID,
            job_id="job-existing",
            already_indexed=False,
            already_indexing=True,
            newly_added=True,
        )
    )
    client = build_client(fake)

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory()))

    assert res.status_code == 202
    assert res.json()["job_id"] == "job-existing"
    assert res.json()["already_indexing"] is True


def test_register_already_indexed_returns_200_with_null_job_id(
    build_client: ClientBuilder, token_factory: Callable[..., str]
) -> None:
    fake = FakeRegisterVideoService(
        result=RegisterResult(
            video_id=VIDEO_ID,
            job_id=None,
            already_indexed=True,
            already_indexing=False,
            newly_added=True,
        )
    )
    client = build_client(fake)

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory()))

    assert res.status_code == 200
    assert res.json()["job_id"] is None
    assert res.json()["already_indexed"] is True


def test_register_already_held_passes_newly_added_false_to_body(
    build_client: ClientBuilder, token_factory: Callable[..., str]
) -> None:
    """라우터가 서비스의 newly_added 신호를 응답 body 로 그대로 통과시킨다(이슈 #27 토스트 분기)."""
    fake = FakeRegisterVideoService(
        result=RegisterResult(
            video_id=VIDEO_ID,
            job_id=None,
            already_indexed=True,
            already_indexing=False,
            newly_added=False,
        )
    )
    client = build_client(fake)

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory()))

    assert res.status_code == 200
    assert res.json()["newly_added"] is False


# --- 워커 enqueue (BackgroundTasks) ----------------------------------------


def test_new_video_enqueues_worker_with_job_and_video(
    build_client: ClientBuilder, token_factory: Callable[..., str]
) -> None:
    worker = FakeIndexingWorker()
    fake = FakeRegisterVideoService(
        result=RegisterResult(
            video_id=VIDEO_ID,
            job_id="job-1",
            already_indexed=False,
            already_indexing=False,
            newly_added=True,
        )
    )
    client = build_client(fake, worker)

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory()))

    assert res.status_code == 201
    assert worker.calls == [("job-1", VIDEO_ID)]  # 새 job 만 워커로 enqueue


def test_already_indexing_does_not_enqueue_worker(
    build_client: ClientBuilder, token_factory: Callable[..., str]
) -> None:
    worker = FakeIndexingWorker()
    fake = FakeRegisterVideoService(
        result=RegisterResult(
            video_id=VIDEO_ID,
            job_id="job-existing",
            already_indexed=False,
            already_indexing=True,
            newly_added=True,
        )
    )
    client = build_client(fake, worker)

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory()))

    assert res.status_code == 202
    assert worker.calls == []  # 진행 중 job 공유 — 중복 워커 금지


def test_already_indexed_does_not_enqueue_worker(
    build_client: ClientBuilder, token_factory: Callable[..., str]
) -> None:
    worker = FakeIndexingWorker()
    fake = FakeRegisterVideoService(
        result=RegisterResult(
            video_id=VIDEO_ID,
            job_id=None,
            already_indexed=True,
            already_indexing=False,
            newly_added=True,
        )
    )
    client = build_client(fake, worker)

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory()))

    assert res.status_code == 200
    assert worker.calls == []


# --- 도메인 에러 → HTTP 매핑 -----------------------------------------------


def test_invalid_url_returns_400_invalid_url(
    build_client: ClientBuilder, token_factory: Callable[..., str]
) -> None:
    fake = FakeRegisterVideoService(exc=InvalidYouTubeUrlError("지원하지 않는 host"))
    client = build_client(fake)

    res = client.post(
        "/videos", json={"url": "https://example.com/foo"}, headers=_auth(token_factory())
    )

    assert res.status_code == 400
    assert res.json()["error_code"] == "invalid_url"
    assert res.json()["retryable"] is False


def test_video_too_long_returns_422_with_duration_code(
    build_client: ClientBuilder, token_factory: Callable[..., str]
) -> None:
    fake = FakeRegisterVideoService(exc=VideoTooLongError(7200))
    client = build_client(fake)

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory()))

    assert res.status_code == 422
    assert res.json()["error_code"] == "video_too_long"


def test_metadata_unavailable_returns_422(
    build_client: ClientBuilder, token_factory: Callable[..., str]
) -> None:
    fake = FakeRegisterVideoService(exc=MetadataUnavailableError(VIDEO_ID))
    client = build_client(fake)

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory()))

    assert res.status_code == 422
    assert res.json()["error_code"] == "metadata_unavailable"


def test_private_video_returns_403(
    build_client: ClientBuilder, token_factory: Callable[..., str]
) -> None:
    fake = FakeRegisterVideoService(exc=PrivateVideoError(VIDEO_ID))
    client = build_client(fake)

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory()))

    assert res.status_code == 403
    assert res.json()["error_code"] == "private_video"
    assert res.json()["retryable"] is False


# --- 인증 -------------------------------------------------------------------


def test_missing_auth_returns_401(build_client: ClientBuilder) -> None:
    fake = FakeRegisterVideoService()
    client = build_client(fake)

    res = client.post("/videos", json={"url": VIDEO_URL})

    assert res.status_code == 401
    assert res.json()["error_code"] == "auth_required"
    assert fake.calls == []  # 인증 실패 시 서비스 미호출


# --- GET /videos ------------------------------------------------------------


class FakeLibraryStore:
    """LibraryStore 테스트 더블 — list_for_user·remove 사용. add 는 본 라우터에서 미호출."""

    def __init__(
        self,
        items_by_user: dict[str, list[LibraryItem]],
        remove_result: bool = True,
        contains_result: bool = True,
    ) -> None:
        self._items_by_user = items_by_user
        self._remove_result = remove_result
        self._contains_result = contains_result
        self.calls: list[str] = []
        self.remove_calls: list[tuple[str, str]] = []
        self.contains_calls: list[tuple[str, str]] = []

    def add(self, user_id: str, video_id: str) -> bool:  # pragma: no cover - 미사용
        raise NotImplementedError

    def list_for_user(self, user_id: str) -> list[LibraryItem]:
        self.calls.append(user_id)
        return self._items_by_user.get(user_id, [])

    def remove(self, user_id: str, video_id: str) -> bool:
        self.remove_calls.append((user_id, video_id))
        return self._remove_result

    def contains(self, user_id: str, video_id: str) -> bool:
        self.contains_calls.append((user_id, video_id))
        return self._contains_result


def _build_get_client(library: FakeLibraryStore) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_library_store] = lambda: library
    return TestClient(app)


def test_list_library_returns_caller_items_only(
    token_factory: Callable[..., str],
) -> None:
    added = datetime(2026, 5, 28, 10, 0, tzinfo=UTC)
    indexed = datetime(2026, 5, 28, 10, 5, tzinfo=UTC)
    library = FakeLibraryStore(
        {
            "u1": [
                LibraryItem(
                    video_id="dQw4w9WgXcQ",
                    title="제목",
                    indexed_at=indexed,
                    added_at=added,
                    status="ready",
                )
            ],
            "u2": [
                LibraryItem(
                    video_id="OTHER_VIDEO",
                    title="남",
                    indexed_at=None,
                    added_at=added,
                    status="indexing",
                )
            ],
        }
    )
    client = _build_get_client(library)

    res = client.get("/videos", headers=_auth(token_factory(sub="u1")))

    assert res.status_code == 200
    assert res.json() == [
        {
            "video_id": "dQw4w9WgXcQ",
            "title": "제목",
            "indexed_at": "2026-05-28T10:05:00Z",
            "added_at": "2026-05-28T10:00:00Z",
            "status": "ready",
            "job_id": None,
        }
    ]
    assert library.calls == ["u1"]  # JWT sub 가 store 로 전달됨


def test_list_library_exposes_job_id_for_indexing_item(
    token_factory: Callable[..., str],
) -> None:
    """진행 중 항목의 job_id 가 응답에 실린다(프론트 전역 SSE 구독 대상)."""
    added = datetime(2026, 5, 28, 10, 0, tzinfo=UTC)
    library = FakeLibraryStore(
        {
            "u1": [
                LibraryItem(
                    video_id="dQw4w9WgXcQ",
                    title="제목",
                    indexed_at=None,
                    added_at=added,
                    status="indexing",
                    job_id="job-42",
                )
            ]
        }
    )
    client = _build_get_client(library)

    res = client.get("/videos", headers=_auth(token_factory(sub="u1")))

    assert res.status_code == 200
    assert res.json()[0]["job_id"] == "job-42"


def test_list_library_returns_empty_array_for_user_without_videos(
    token_factory: Callable[..., str],
) -> None:
    library = FakeLibraryStore({})
    client = _build_get_client(library)

    res = client.get("/videos", headers=_auth(token_factory()))

    assert res.status_code == 200
    assert res.json() == []


def test_list_library_serializes_null_indexed_at(token_factory: Callable[..., str]) -> None:
    """indexed_at 이 null 인 미인덱싱 영상도 라이브러리에 포함된다(이슈 #4 acceptance)."""
    library = FakeLibraryStore(
        {
            "u1": [
                LibraryItem(
                    video_id="vid_pending_",
                    title="대기중 영상",
                    indexed_at=None,
                    added_at=datetime(2026, 5, 28, 9, 0, tzinfo=UTC),
                    status="indexing",
                )
            ]
        }
    )
    client = _build_get_client(library)

    res = client.get("/videos", headers=_auth(token_factory(sub="u1")))

    assert res.status_code == 200
    assert res.json()[0]["indexed_at"] is None


def test_list_library_requires_auth() -> None:
    library = FakeLibraryStore({})
    client = _build_get_client(library)

    res = client.get("/videos")

    assert res.status_code == 401
    assert res.json()["error_code"] == "auth_required"
    assert library.calls == []


# --- DELETE /videos/{video_id}/library --------------------------------------


def test_remove_from_library_returns_204(token_factory: Callable[..., str]) -> None:
    library = FakeLibraryStore({})
    client = _build_get_client(library)

    res = client.delete("/videos/dQw4w9WgXcQ/library", headers=_auth(token_factory(sub="u1")))

    assert res.status_code == 204
    assert res.content == b""  # 본문 없음
    assert library.remove_calls == [("u1", "dQw4w9WgXcQ")]  # JWT sub·경로 video_id 전달


def test_remove_from_library_idempotent_when_absent(
    token_factory: Callable[..., str],
) -> None:
    """담지 않은 영상을 빼도 204(멱등) — store 가 False 를 반환해도 에러로 바꾸지 않는다."""
    library = FakeLibraryStore({}, remove_result=False)
    client = _build_get_client(library)

    res = client.delete("/videos/dQw4w9WgXcQ/library", headers=_auth(token_factory(sub="u1")))

    assert res.status_code == 204
    assert library.remove_calls == [("u1", "dQw4w9WgXcQ")]


def test_remove_from_library_requires_auth() -> None:
    library = FakeLibraryStore({})
    client = _build_get_client(library)

    res = client.delete("/videos/dQw4w9WgXcQ/library")

    assert res.status_code == 401
    assert res.json()["error_code"] == "auth_required"
    assert library.remove_calls == []  # 인증 실패 시 store 미호출


# --- GET /videos/{video_id} -------------------------------------------------


class FakeVideoStore:
    """VideoStore 테스트 더블 — get 만 사용. create 는 본 라우터에서 미호출."""

    def __init__(self, videos: dict[str, Video]) -> None:
        self._videos = videos
        self.calls: list[str] = []

    def get(self, video_id: str) -> Video | None:
        self.calls.append(video_id)
        return self._videos.get(video_id)

    def create(  # pragma: no cover - 미사용
        self, video_id: str, title: str, duration_sec: int
    ) -> None:
        raise NotImplementedError

    def mark_indexed(self, video_id: str) -> None:  # pragma: no cover - 미사용
        raise NotImplementedError


class FakeChapterStore:
    """ChapterStore 테스트 더블 — list_for_video 만 사용."""

    def __init__(self, chapters_by_video: dict[str, list[Chapter]]) -> None:
        self._chapters_by_video = chapters_by_video

    def insert_all(  # pragma: no cover - 미사용
        self, video_id: str, chapters: list[Chapter]
    ) -> None:
        raise NotImplementedError

    def list_for_video(self, video_id: str) -> list[Chapter]:
        return self._chapters_by_video.get(video_id, [])


class FakeJobStore:
    """JobStore 테스트 더블 — find_latest_by_video 만 사용."""

    def __init__(self, latest_by_video: dict[str, IndexingJob]) -> None:
        self._latest_by_video = latest_by_video

    def find_latest_by_video(self, video_id: str) -> IndexingJob | None:
        return self._latest_by_video.get(video_id)


def _build_detail_client(
    store: FakeVideoStore,
    chapter_store: FakeChapterStore | None = None,
    job_store: FakeJobStore | None = None,
    library: FakeLibraryStore | None = None,
) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_video_store] = lambda: store
    app.dependency_overrides[get_chapter_store] = lambda: chapter_store or FakeChapterStore({})
    app.dependency_overrides[get_job_store] = lambda: job_store or FakeJobStore({})
    # 상세 게이트(소유권)용. 기본은 담긴 것으로 간주(contains→True), "안 담은 영상" 케이스만 False.
    app.dependency_overrides[get_library_store] = lambda: library or FakeLibraryStore({})
    return TestClient(app)


def test_get_video_detail_returns_metadata_with_indexed_at(
    token_factory: Callable[..., str],
) -> None:
    indexed = datetime(2026, 5, 28, 10, 5, tzinfo=UTC)
    store = FakeVideoStore(
        {VIDEO_ID: Video(video_id=VIDEO_ID, title="제목", duration_sec=600, indexed_at=indexed)}
    )
    client = _build_detail_client(store)

    res = client.get(f"/videos/{VIDEO_ID}", headers=_auth(token_factory()))

    assert res.status_code == 200
    assert res.json() == {
        "video_id": VIDEO_ID,
        "title": "제목",
        "duration_sec": 600,
        "indexed_at": "2026-05-28T10:05:00Z",
        "chapters": [],
        "job": None,  # 인덱싱 기록 없는 영상은 job null
    }
    assert store.calls == [VIDEO_ID]


def test_get_video_detail_allows_null_indexed_at_and_empty_chapters(
    token_factory: Callable[..., str],
) -> None:
    """본 슬라이스에선 indexed_at null + chapters: [] 가 정상 응답(이슈 #4 acceptance)."""
    store = FakeVideoStore(
        {VIDEO_ID: Video(video_id=VIDEO_ID, title="대기", duration_sec=1200, indexed_at=None)}
    )
    client = _build_detail_client(store)

    res = client.get(f"/videos/{VIDEO_ID}", headers=_auth(token_factory()))

    assert res.status_code == 200
    body = res.json()
    assert body["indexed_at"] is None
    assert body["chapters"] == []
    assert body["job"] is None


def test_get_video_detail_running_job_returns_progress_without_chapters(
    token_factory: Callable[..., str],
) -> None:
    """인덱싱 진행 중: 챕터는 아직 없고 job 에 현재 단계·진행도가 실린다."""
    store = FakeVideoStore(
        {VIDEO_ID: Video(video_id=VIDEO_ID, title="진행중", duration_sec=600, indexed_at=None)}
    )
    job_store = FakeJobStore(
        {
            VIDEO_ID: IndexingJob(
                job_id="job-run",
                video_id=VIDEO_ID,
                user_id="u1",
                status="running",
                stage="chapter_split",
                stage_index=2,
                total_stages=7,
            )
        }
    )
    client = _build_detail_client(store, job_store=job_store)

    res = client.get(f"/videos/{VIDEO_ID}", headers=_auth(token_factory()))

    assert res.status_code == 200
    body = res.json()
    assert body["chapters"] == []
    assert body["job"] == {
        "job_id": "job-run",
        "status": "running",
        "stage": "chapter_split",
        "stage_index": 2,
        "total_stages": 7,
        "error": None,
    }


def test_get_video_detail_completed_job_returns_chapters_ordered(
    token_factory: Callable[..., str],
) -> None:
    """완료: 목차 목록 + completed job 동반."""
    indexed = datetime(2026, 5, 28, 10, 5, tzinfo=UTC)
    store = FakeVideoStore(
        {VIDEO_ID: Video(video_id=VIDEO_ID, title="완료", duration_sec=600, indexed_at=indexed)}
    )
    chapter_store = FakeChapterStore(
        {
            VIDEO_ID: [
                Chapter(chapter_index=0, title="인트로", start_sec=0, end_sec=90),
                Chapter(chapter_index=1, title="본론", start_sec=90, end_sec=600),
            ]
        }
    )
    job_store = FakeJobStore(
        {
            VIDEO_ID: IndexingJob(
                job_id="job-done",
                video_id=VIDEO_ID,
                user_id="u1",
                status="completed",
                stage="bm25_build",
                stage_index=7,
                total_stages=7,
            )
        }
    )
    client = _build_detail_client(store, chapter_store=chapter_store, job_store=job_store)

    res = client.get(f"/videos/{VIDEO_ID}", headers=_auth(token_factory()))

    assert res.status_code == 200
    body = res.json()
    assert body["chapters"] == [
        {"chapter_index": 0, "title": "인트로", "start_sec": 0, "end_sec": 90},
        {"chapter_index": 1, "title": "본론", "start_sec": 90, "end_sec": 600},
    ]
    assert body["job"]["status"] == "completed"
    assert body["job"]["job_id"] == "job-done"


def test_get_video_detail_failed_job_carries_error(
    token_factory: Callable[..., str],
) -> None:
    """실패: job.status=failed + error 페이로드 그대로 노출."""
    store = FakeVideoStore(
        {VIDEO_ID: Video(video_id=VIDEO_ID, title="실패", duration_sec=600, indexed_at=None)}
    )
    error = {"error_code": "transcript_unavailable", "message": "자막 없음", "retryable": False}
    job_store = FakeJobStore(
        {
            VIDEO_ID: IndexingJob(
                job_id="job-fail",
                video_id=VIDEO_ID,
                user_id="u1",
                status="failed",
                stage="transcript_fetch",
                stage_index=1,
                total_stages=7,
                error=error,
            )
        }
    )
    client = _build_detail_client(store, job_store=job_store)

    res = client.get(f"/videos/{VIDEO_ID}", headers=_auth(token_factory()))

    assert res.status_code == 200
    body = res.json()
    assert body["chapters"] == []
    assert body["job"]["status"] == "failed"
    assert body["job"]["error"] == error


def test_get_video_detail_returns_404_when_missing(
    token_factory: Callable[..., str],
) -> None:
    store = FakeVideoStore({})
    client = _build_detail_client(store)

    res = client.get(f"/videos/{VIDEO_ID}", headers=_auth(token_factory()))

    assert res.status_code == 404
    assert res.json()["error_code"] == "video_not_found"


def test_get_video_detail_not_in_library_returns_404(
    token_factory: Callable[..., str],
) -> None:
    """담지 않은 영상은 전역에 존재해도 404(존재 노출 최소화). 게이트가 video_store 보다 먼저라
    video_store.get 도 호출되지 않는다 — 다른 사용자의 영상 상세 누출 차단."""
    indexed = datetime(2026, 5, 28, 10, 5, tzinfo=UTC)
    store = FakeVideoStore(
        {
            VIDEO_ID: Video(
                video_id=VIDEO_ID, title="남의 영상", duration_sec=600, indexed_at=indexed
            )
        }
    )
    library = FakeLibraryStore({}, contains_result=False)
    client = _build_detail_client(store, library=library)

    res = client.get(f"/videos/{VIDEO_ID}", headers=_auth(token_factory()))

    assert res.status_code == 404
    assert res.json()["error_code"] == "video_not_found"
    assert store.calls == []  # 게이트가 먼저 막아 영상 메타 조회 자체를 안 함


def test_get_video_detail_requires_auth() -> None:
    store = FakeVideoStore({})
    client = _build_detail_client(store)

    res = client.get(f"/videos/{VIDEO_ID}")

    assert res.status_code == 401
    assert res.json()["error_code"] == "auth_required"
    assert store.calls == []

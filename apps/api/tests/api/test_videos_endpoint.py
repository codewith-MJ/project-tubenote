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
    get_indexing_worker,
    get_library_store,
    get_register_video_service,
    get_video_store,
)
from api.main import create_app
from application.register_video_service import RegisterResult, VideoTooLongError
from domain.url_parsing import InvalidYouTubeUrlError
from ports.library_store import LibraryItem
from ports.transcript_source import MetadataUnavailableError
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
            video_id=VIDEO_ID, job_id="job-1", already_indexed=False, already_indexing=False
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
            video_id=VIDEO_ID, job_id=None, already_indexed=True, already_indexing=False
        )
    )
    client = build_client(fake)

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory()))

    assert res.status_code == 200
    assert res.json()["job_id"] is None
    assert res.json()["already_indexed"] is True


# --- 워커 enqueue (BackgroundTasks) ----------------------------------------


def test_new_video_enqueues_worker_with_job_and_video(
    build_client: ClientBuilder, token_factory: Callable[..., str]
) -> None:
    worker = FakeIndexingWorker()
    fake = FakeRegisterVideoService(
        result=RegisterResult(
            video_id=VIDEO_ID, job_id="job-1", already_indexed=False, already_indexing=False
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
            video_id=VIDEO_ID, job_id="job-existing", already_indexed=False, already_indexing=True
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
            video_id=VIDEO_ID, job_id=None, already_indexed=True, already_indexing=False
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
    assert res.json()["detail"]["error_code"] == "invalid_url"
    assert res.json()["detail"]["retryable"] is False


def test_video_too_long_returns_422_with_duration_code(
    build_client: ClientBuilder, token_factory: Callable[..., str]
) -> None:
    fake = FakeRegisterVideoService(exc=VideoTooLongError(7200))
    client = build_client(fake)

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory()))

    assert res.status_code == 422
    assert res.json()["detail"]["error_code"] == "video_too_long"


def test_metadata_unavailable_returns_422(
    build_client: ClientBuilder, token_factory: Callable[..., str]
) -> None:
    fake = FakeRegisterVideoService(exc=MetadataUnavailableError(VIDEO_ID))
    client = build_client(fake)

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory()))

    assert res.status_code == 422
    assert res.json()["detail"]["error_code"] == "metadata_unavailable"


# --- 인증 -------------------------------------------------------------------


def test_missing_auth_returns_401(build_client: ClientBuilder) -> None:
    fake = FakeRegisterVideoService()
    client = build_client(fake)

    res = client.post("/videos", json={"url": VIDEO_URL})

    assert res.status_code == 401
    assert res.json()["detail"]["error_code"] == "auth_required"
    assert fake.calls == []  # 인증 실패 시 서비스 미호출


# --- GET /videos ------------------------------------------------------------


class FakeLibraryStore:
    """LibraryStore 테스트 더블 — list_for_user 만 사용. add 는 본 라우터에서 미호출."""

    def __init__(self, items_by_user: dict[str, list[LibraryItem]]) -> None:
        self._items_by_user = items_by_user
        self.calls: list[str] = []

    def add(self, user_id: str, video_id: str) -> None:  # pragma: no cover - 미사용
        raise NotImplementedError

    def list_for_user(self, user_id: str) -> list[LibraryItem]:
        self.calls.append(user_id)
        return self._items_by_user.get(user_id, [])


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
                    video_id="dQw4w9WgXcQ", title="제목", indexed_at=indexed, added_at=added
                )
            ],
            "u2": [
                LibraryItem(video_id="OTHER_VIDEO", title="남", indexed_at=None, added_at=added)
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
        }
    ]
    assert library.calls == ["u1"]  # JWT sub 가 store 로 전달됨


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
    assert res.json()["detail"]["error_code"] == "auth_required"
    assert library.calls == []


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


def _build_detail_client(store: FakeVideoStore) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_video_store] = lambda: store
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


def test_get_video_detail_returns_404_when_missing(
    token_factory: Callable[..., str],
) -> None:
    store = FakeVideoStore({})
    client = _build_detail_client(store)

    res = client.get(f"/videos/{VIDEO_ID}", headers=_auth(token_factory()))

    assert res.status_code == 404
    assert res.json()["detail"]["error_code"] == "video_not_found"


def test_get_video_detail_requires_auth() -> None:
    store = FakeVideoStore({})
    client = _build_detail_client(store)

    res = client.get(f"/videos/{VIDEO_ID}")

    assert res.status_code == 401
    assert res.json()["detail"]["error_code"] == "auth_required"
    assert store.calls == []

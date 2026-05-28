"""POST /videos E2E — HTTP 매핑·인증 검증.

서비스(RegisterVideoService)의 3-state 분기·동시성 충돌 변환은 application·adapters
레이어에서 이미 검증됨. 이 파일은 라우터 책임(요청 파싱, 서비스 호출, 결과·예외 →
HTTP status·error envelope 매핑)만 검증한다.

FakeRegisterVideoService 를 dependency_overrides 로 주입해 DB·네트워크 없이 돈다.
"""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from api.dependencies import get_register_video_service
from api.main import create_app
from application.register_video_service import RegisterResult, VideoTooLongError
from domain.url_parsing import InvalidYouTubeUrlError
from ports.transcript_source import MetadataUnavailableError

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


ClientBuilder = Callable[[FakeRegisterVideoService], TestClient]


@pytest.fixture
def build_client() -> ClientBuilder:
    def _build(fake: FakeRegisterVideoService) -> TestClient:
        app = create_app()
        app.dependency_overrides[get_register_video_service] = lambda: fake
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

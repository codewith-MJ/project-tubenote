"""표준 에러 계약 통합 테스트 (#36 U3).

합격 조건: 모든 4xx/5xx REST 응답과 SSE error 프레임이 정확히 최상위 봉투
``{error_code, message, retryable}`` 형태를 갖는다(비표준 키 누수 없음). 각 라우터 테스트는
error_code 값만 확인하므로, 이 파일이 "봉투 모양" 자체를 각 핸들러·분기마다 한곳에서 보증한다.

순수 fake + dependency_overrides 로만 유발한다(실 Postgres/Qdrant/Ollama 비의존) — pre-push
pytest 에서 항상 실행되는 빠른 계약 가드. JWKS 는 conftest 가 stub, token_factory 도 거기 있다.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.dependencies import (
    get_ask_service,
    get_chapter_store,
    get_indexing_worker,
    get_job_store,
    get_library_store,
    get_register_video_service,
    get_video_store,
)
from api.main import create_app
from application.ask_service import AskNoGrounding
from application.register_video_service import RegisterResult, VideoTooLongError
from domain.url_parsing import InvalidYouTubeUrlError
from ports.transcript_source import MetadataUnavailableError, PrivateVideoError
from ports.video_store import Video

VIDEO_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
VIDEO_ID = "dQw4w9WgXcQ"
JOB_ID = "job-1"
QUERY = "데코레이터란 무엇인가"


# --- 단언 헬퍼 --------------------------------------------------------------


def assert_envelope(body: dict[str, Any], *, code: str, retryable: bool) -> None:
    """봉투에 정확히 세 키만 + 값 검증. message 는 비어 있지 않은 일반화 문자열."""
    assert set(body) == {"error_code", "message", "retryable"}  # 비표준 키 누수 금지
    assert body["error_code"] == code
    assert isinstance(body["message"], str) and body["message"]
    assert body["retryable"] is retryable


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _parse_events(body: str) -> list[tuple[str, dict[str, Any]]]:
    """SSE 본문에서 (event, data) 쌍을 뽑는다(test_ask_endpoint 헬퍼와 동형)."""
    events: list[tuple[str, dict[str, Any]]] = []
    name: str | None = None
    for line in body.splitlines():
        if line.startswith("event:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("data:") and name is not None:
            events.append((name, json.loads(line.split(":", 1)[1].strip())))
            name = None
    return events


# --- fake ------------------------------------------------------------------


class _FakeRegisterVideoService:
    """미리 설정된 결과 반환 또는 예외 raise(test_videos_endpoint 패턴)."""

    def __init__(
        self, *, result: RegisterResult | None = None, exc: Exception | None = None
    ) -> None:
        self._result = result
        self._exc = exc

    def register(self, user_id: str, url: str) -> RegisterResult:
        if self._exc is not None:
            raise self._exc
        assert self._result is not None
        return self._result


class _NoopWorker:
    def __call__(self, job_id: str, video_id: str) -> None:  # pragma: no cover - 미호출
        pass


class _FakeVideoStore:
    """get 만 사용. None → video_not_found, indexed_at 로 /ask 가드 분기."""

    def __init__(self, video: Video | None) -> None:
        self._video = video

    def get(self, video_id: str) -> Video | None:
        return self._video


class _FakeChapterStore:
    def list_for_video(self, video_id: str) -> list:  # type: ignore[type-arg]
        return []


class _FakeDetailJobStore:
    """GET /videos/{id} 상세가 부르는 find_latest_by_video 만 제공."""

    def find_latest_by_video(self, video_id: str) -> None:
        return None


class _FakeJobStore:
    """GET /jobs/{id} 가 부르는 get 만 제공 — None → job_not_found."""

    def get(self, job_id: str) -> None:
        return None


class _FakeLibrary:
    """/ask 소유권 가드용 — contains 만 사용."""

    def __init__(self, *, contains: bool) -> None:
        self._contains = contains

    def contains(self, user_id: str, video_id: str) -> bool:
        return self._contains


def _dummy_ask_service(*args: Any, **kwargs: Any) -> Any:  # pragma: no cover - 미호출
    """indexing_incomplete 케이스용 — 가드가 먼저 raise 하므로 호출되지 않지만, 의존성
    해석 단계에서 실 Ask 그래프(provider())가 만들어지는 걸 막는다."""
    raise AssertionError("가드를 통과하지 못해야 한다")


def _build_videos_client(service: _FakeRegisterVideoService) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_register_video_service] = lambda: service
    app.dependency_overrides[get_indexing_worker] = lambda: _NoopWorker()
    return TestClient(app)


# --- REST: 도메인 예외 핸들러 4종 -------------------------------------------


@pytest.mark.parametrize(
    ("exc", "status", "code"),
    [
        (InvalidYouTubeUrlError("지원하지 않는 host"), 400, "invalid_url"),
        (VideoTooLongError(7200), 422, "video_too_long"),
        (MetadataUnavailableError(VIDEO_ID), 422, "metadata_unavailable"),
        (PrivateVideoError(VIDEO_ID), 403, "private_video"),
    ],
)
def test_domain_exception_envelopes(
    exc: Exception,
    status: int,
    code: str,
    token_factory: Callable[..., str],
) -> None:
    client = _build_videos_client(_FakeRegisterVideoService(exc=exc))

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory()))

    assert res.status_code == status
    assert_envelope(res.json(), code=code, retryable=False)


# --- REST: HTTPException(dict detail) 언랩 -----------------------------------


def test_video_not_found_envelope(token_factory: Callable[..., str]) -> None:
    app = create_app()
    # 담긴 영상(contains=True)이지만 video_store 에 없는 경우의 404 봉투 검증.
    app.dependency_overrides[get_library_store] = lambda: _FakeLibrary(contains=True)
    app.dependency_overrides[get_video_store] = lambda: _FakeVideoStore(None)
    app.dependency_overrides[get_chapter_store] = lambda: _FakeChapterStore()
    app.dependency_overrides[get_job_store] = lambda: _FakeDetailJobStore()
    client = TestClient(app)

    res = client.get(f"/videos/{VIDEO_ID}", headers=_auth(token_factory()))

    assert res.status_code == 404
    assert_envelope(res.json(), code="video_not_found", retryable=False)


def test_auth_required_envelope() -> None:
    # 토큰 없음 → get_current_user 가 401 을 던진다(미들웨어는 거부 안 하고 통과만).
    client = _build_videos_client(_FakeRegisterVideoService())

    res = client.post("/videos", json={"url": VIDEO_URL})

    assert res.status_code == 401
    assert_envelope(res.json(), code="auth_required", retryable=False)


def test_job_not_found_envelope(token_factory: Callable[..., str]) -> None:
    app = create_app()
    app.dependency_overrides[get_job_store] = lambda: _FakeJobStore()
    client = TestClient(app)

    res = client.get(f"/jobs/{JOB_ID}", headers=_auth(token_factory()))

    assert res.status_code == 404
    assert_envelope(res.json(), code="job_not_found", retryable=False)


# --- REST: indexing_incomplete (유일한 retryable=True 4xx) -------------------


def test_indexing_incomplete_envelope(token_factory: Callable[..., str]) -> None:
    app = create_app()
    # 소유권 통과 + 미인덱싱(indexed_at None) → 409. ask 서비스는 가드 전이라 미호출이지만,
    # 의존성 해석 시 실 그래프가 만들어지는 걸 막으려 더미로 오버라이드한다(provider() 회피).
    app.dependency_overrides[get_library_store] = lambda: _FakeLibrary(contains=True)
    app.dependency_overrides[get_video_store] = lambda: _FakeVideoStore(
        Video(video_id=VIDEO_ID, title="대기", duration_sec=600, indexed_at=None)
    )
    app.dependency_overrides[get_ask_service] = lambda: _dummy_ask_service
    client = TestClient(app)

    res = client.post(
        "/ask", json={"video_id": VIDEO_ID, "query": QUERY}, headers=_auth(token_factory())
    )

    assert res.status_code == 409
    assert_envelope(res.json(), code="indexing_incomplete", retryable=True)


# --- REST: HTTPException(문자열 detail) 표준화 -------------------------------


def test_unknown_route_envelope() -> None:
    # 라우팅 단계 404(문자열 detail "Not Found") → _generic_code 로 표준화. 미들웨어가
    # 거부 안 하고 엔드포인트가 없어 auth 의존성도 안 타므로 토큰 불필요.
    client = _build_videos_client(_FakeRegisterVideoService())

    res = client.get("/no-such-path")

    assert res.status_code == 404
    assert_envelope(res.json(), code="not_found", retryable=False)


# --- REST: RequestValidationError -------------------------------------------


def test_request_validation_envelope(token_factory: Callable[..., str]) -> None:
    # url 누락 body → 422 invalid_request. 유효 토큰으로 auth 통과 후 body 검증에서 실패.
    client = _build_videos_client(_FakeRegisterVideoService())

    res = client.post("/videos", json={}, headers=_auth(token_factory()))

    assert res.status_code == 422
    assert_envelope(res.json(), code="invalid_request", retryable=False)


# --- REST: catch-all internal_error (이 경로 최초 커버리지) ------------------


def test_catch_all_internal_error_envelope(token_factory: Callable[..., str]) -> None:
    # 매핑 안 된 예외 → catch-all 500. TestClient 가 예외를 re-raise 하지 않도록
    # raise_server_exceptions=False 로 빌드해야 핸들러가 만든 500 응답을 받는다.
    app = create_app()
    app.dependency_overrides[get_register_video_service] = lambda: _FakeRegisterVideoService(
        exc=RuntimeError("boom")
    )
    app.dependency_overrides[get_indexing_worker] = lambda: _NoopWorker()
    client = TestClient(app, raise_server_exceptions=False)

    res = client.post("/videos", json={"url": VIDEO_URL}, headers=_auth(token_factory()))

    assert res.status_code == 500
    assert_envelope(res.json(), code="internal_error", retryable=True)


# --- SSE: /ask error 프레임 -------------------------------------------------


def _build_ask_sse_client(service: Callable[..., Any]) -> TestClient:
    """소유권·인덱싱 가드를 통과시키고(indexed_at 채운 Video) ask 서비스를 fake 로 바인딩."""
    app = create_app()
    app.dependency_overrides[get_library_store] = lambda: _FakeLibrary(contains=True)
    app.dependency_overrides[get_video_store] = lambda: _FakeVideoStore(
        Video(
            video_id=VIDEO_ID,
            title="완료",
            duration_sec=600,
            indexed_at=datetime(2026, 6, 1, tzinfo=UTC),
        )
    )
    app.dependency_overrides[get_ask_service] = lambda: service
    return TestClient(app)


def _last_error_frame(body: str) -> dict[str, Any]:
    errors = [data for name, data in _parse_events(body) if name == "error"]
    assert len(errors) == 1, f"error 프레임이 정확히 1개여야 함: {body!r}"
    return errors[0]


def test_sse_no_grounding_envelope(token_factory: Callable[..., str]) -> None:
    def service(user_id: str, video_id: str, query: str, *, emit: Callable[[str], None]) -> Any:
        return AskNoGrounding()  # 기본 error_code="no_grounding", retryable=True

    client = _build_ask_sse_client(service)

    res = client.post(
        "/ask", json={"video_id": VIDEO_ID, "query": QUERY}, headers=_auth(token_factory())
    )

    assert res.status_code == 200  # SSE 는 200 이 먼저 나가고 본문 프레임으로 에러를 알린다
    assert_envelope(_last_error_frame(res.text), code="no_grounding", retryable=True)


def test_sse_internal_error_envelope(token_factory: Callable[..., str]) -> None:
    def service(user_id: str, video_id: str, query: str, *, emit: Callable[[str], None]) -> Any:
        raise RuntimeError("graph boom")  # 워커 스레드가 잡아 error 프레임으로 변환

    client = _build_ask_sse_client(service)

    res = client.post(
        "/ask", json={"video_id": VIDEO_ID, "query": QUERY}, headers=_auth(token_factory())
    )

    assert res.status_code == 200
    assert_envelope(_last_error_frame(res.text), code="internal_error", retryable=True)

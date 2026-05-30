"""GET /jobs/{job_id} E2E — 진행 상태 단건 조회.

FakeJobStore 를 dependency_overrides 로 주입해 DB 없이 라우터 책임(조회 결과·없음·
인증 → HTTP 매핑)만 검증한다. 소유자 검사는 하지 않는다(202 공유: job 의 user_id 는
첫 등록자라, 공유하는 다른 사용자도 같은 job_id 로 진행률을 봐야 함 — User Story 14).
"""

from collections.abc import Callable

from fastapi.testclient import TestClient

from api.dependencies import get_job_store
from api.main import create_app
from ports.job_store import IndexingJob

JOB_ID = "11111111-1111-1111-1111-111111111111"
VIDEO_ID = "dQw4w9WgXcQ"


class FakeJobStore:
    def __init__(self, job: IndexingJob | None) -> None:
        self._job = job
        self.calls: list[str] = []

    def get(self, job_id: str) -> IndexingJob | None:
        self.calls.append(job_id)
        return self._job


def _build_client(store: FakeJobStore) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_job_store] = lambda: store
    return TestClient(app)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _job(**overrides: object) -> IndexingJob:
    base: dict[str, object] = {
        "job_id": JOB_ID,
        "video_id": VIDEO_ID,
        "user_id": "owner-1",
        "status": "running",
        "stage": "chapter_split",
        "stage_index": 2,
        "total_stages": 7,
        "error": None,
    }
    base.update(overrides)
    return IndexingJob(**base)  # type: ignore[arg-type]


def test_get_running_job_returns_stage_progress(
    token_factory: Callable[..., str],
) -> None:
    store = FakeJobStore(_job())
    client = _build_client(store)

    res = client.get(f"/jobs/{JOB_ID}", headers=_auth(token_factory()))

    assert res.status_code == 200
    assert res.json() == {
        "status": "running",
        "stage": "chapter_split",
        "stage_index": 2,
        "total_stages": 7,
        "error": None,
    }
    assert store.calls == [JOB_ID]


def test_get_pending_job_has_null_stage(token_factory: Callable[..., str]) -> None:
    store = FakeJobStore(_job(status="pending", stage=None, stage_index=0, total_stages=7))
    client = _build_client(store)

    res = client.get(f"/jobs/{JOB_ID}", headers=_auth(token_factory()))

    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "pending"
    assert body["stage"] is None
    assert body["stage_index"] == 0


def test_get_failed_job_includes_error_object(token_factory: Callable[..., str]) -> None:
    store = FakeJobStore(
        _job(
            status="failed",
            error={
                "error_code": "no_transcript",
                "message": "자막이 없어 인덱싱할 수 없습니다.",
                "retryable": False,
            },
        )
    )
    client = _build_client(store)

    res = client.get(f"/jobs/{JOB_ID}", headers=_auth(token_factory()))

    assert res.status_code == 200
    assert res.json()["error"]["error_code"] == "no_transcript"
    assert res.json()["error"]["retryable"] is False


def test_get_missing_job_returns_404(token_factory: Callable[..., str]) -> None:
    store = FakeJobStore(None)
    client = _build_client(store)

    res = client.get(f"/jobs/{JOB_ID}", headers=_auth(token_factory()))

    assert res.status_code == 404
    assert res.json()["detail"]["error_code"] == "job_not_found"


def test_get_job_requires_auth() -> None:
    store = FakeJobStore(_job())
    client = _build_client(store)

    res = client.get(f"/jobs/{JOB_ID}")

    assert res.status_code == 401
    assert res.json()["detail"]["error_code"] == "auth_required"
    assert store.calls == []

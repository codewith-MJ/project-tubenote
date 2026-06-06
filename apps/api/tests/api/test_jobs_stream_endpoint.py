"""GET /jobs/{job_id}/stream E2E — SSE 진행률.

real InMemoryProgressBroker + FakeJobStore 로 구동한다. 스냅샷 분기(terminal 즉시 종료·
404)는 동시성 없이, 라이브 시퀀스는 구독 등록을 기다렸다 publish 하는 백그라운드 스레드로
검증한다.
"""

import json
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from adapters.progress.broker import InMemoryProgressBroker
from api.dependencies import get_job_store, get_progress_broker, get_video_store
from api.main import create_app
from ports.job_store import IndexingJob
from ports.progress_publisher import ProgressEvent
from ports.video_store import Video

JOB_ID = "11111111-1111-1111-1111-111111111111"
VIDEO_ID = "dQw4w9WgXcQ"
INDEXED_AT = datetime(2026, 5, 28, 12, 0, tzinfo=UTC)


class FakeJobStore:
    def __init__(self, job: IndexingJob | None) -> None:
        self._job = job

    def get(self, job_id: str) -> IndexingJob | None:
        return self._job


class FakeVideoStore:
    """completed 스냅샷이 읽는 videos.indexed_at 만 돌려준다."""

    def __init__(self, indexed_at: datetime | None = INDEXED_AT) -> None:
        self._indexed_at = indexed_at

    def get(self, video_id: str) -> Video:
        return Video(video_id=video_id, title="t", duration_sec=120, indexed_at=self._indexed_at)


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


def _build(
    store: FakeJobStore,
    broker: InMemoryProgressBroker,
    video_store: FakeVideoStore | None = None,
) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_job_store] = lambda: store
    app.dependency_overrides[get_progress_broker] = lambda: broker
    app.dependency_overrides[get_video_store] = lambda: video_store or FakeVideoStore()
    return TestClient(app)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _parse_events(body: str) -> list[tuple[str, dict]]:
    """SSE 본문 → (event, data) 목록. keepalive 주석(`:`)은 무시."""
    events: list[tuple[str, dict]] = []
    name: str | None = None
    for line in body.splitlines():
        if line.startswith("event:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("data:") and name is not None:
            events.append((name, json.loads(line.split(":", 1)[1].strip())))
            name = None
    return events


def test_stream_missing_job_returns_404(token_factory: Callable[..., str]) -> None:
    client = _build(FakeJobStore(None), InMemoryProgressBroker())

    res = client.get(f"/jobs/{JOB_ID}/stream", headers=_auth(token_factory()))

    assert res.status_code == 404
    assert res.json()["detail"]["error_code"] == "job_not_found"


def test_stream_already_completed_emits_completed_and_closes(
    token_factory: Callable[..., str],
) -> None:
    client = _build(FakeJobStore(_job(status="completed")), InMemoryProgressBroker())

    res = client.get(f"/jobs/{JOB_ID}/stream", headers=_auth(token_factory()))

    assert res.status_code == 200
    events = _parse_events(res.text)
    # 완주 스냅샷: indexed_at 은 videos.indexed_at(라이브 완료 이벤트와 동일 정보원)에서 읽음
    assert events == [("completed", {"job_id": JOB_ID, "indexed_at": INDEXED_AT.isoformat()})]


def test_stream_already_failed_emits_error(token_factory: Callable[..., str]) -> None:
    err = {"error_code": "no_transcript", "message": "자막 없음", "retryable": False}
    client = _build(FakeJobStore(_job(status="failed", error=err)), InMemoryProgressBroker())

    res = client.get(f"/jobs/{JOB_ID}/stream", headers=_auth(token_factory()))

    assert res.status_code == 200
    events = _parse_events(res.text)
    assert events == [("error", err)]


def test_stream_live_events_follow_snapshot_in_order(
    token_factory: Callable[..., str],
) -> None:
    broker = InMemoryProgressBroker()
    client = _build(FakeJobStore(_job(status="running", stage="chapter_split")), broker)

    def _publish_when_subscribed() -> None:
        deadline = time.monotonic() + 5
        while broker.subscriber_count(JOB_ID) == 0:
            if time.monotonic() > deadline:
                return
            time.sleep(0.01)
        broker.publish(JOB_ID, ProgressEvent("stage_completed", {"stage": "chapter_split"}))
        broker.publish(
            JOB_ID,
            ProgressEvent("stage_started", {"stage": "chunking", "stage_index": 3}),
        )
        broker.publish(JOB_ID, ProgressEvent("stage_completed", {"stage": "chunking"}))
        broker.publish(JOB_ID, ProgressEvent("completed", {"job_id": JOB_ID, "indexed_at": None}))

    publisher = threading.Thread(target=_publish_when_subscribed)
    publisher.start()
    try:
        with client.stream("GET", f"/jobs/{JOB_ID}/stream", headers=_auth(token_factory())) as res:
            assert res.status_code == 200
            body = "".join(res.iter_text())
    finally:
        publisher.join()

    names = [name for name, _ in _parse_events(body)]
    # 스냅샷(running stage 2) → stage_started, 이어서 라이브 4건이 순서대로.
    assert names == [
        "stage_started",
        "stage_completed",
        "stage_started",
        "stage_completed",
        "completed",
    ]


def test_stream_requires_auth() -> None:
    client = _build(FakeJobStore(_job()), InMemoryProgressBroker())

    res = client.get(f"/jobs/{JOB_ID}/stream")

    assert res.status_code == 401
    assert res.json()["detail"]["error_code"] == "auth_required"

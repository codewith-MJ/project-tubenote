"""FastAPI dependency provider — 라우터가 application 서비스를 받는 통로.

실제 배선은 create_app() 에서 app.state.register_video_service 에 인스턴스 1개를
저장한다. 라우터는 이 provider 를 Depends() 로 받고, 테스트는 app.dependency_overrides
로 provider 자체를 fake 로 교체한다(DB·네트워크 우회).
"""

from collections.abc import Callable

from fastapi import Request

from adapters.progress.broker import InMemoryProgressBroker
from application.register_video_service import RegisterVideoService
from ports.chapter_store import ChapterStore
from ports.job_store import JobStore
from ports.library_store import LibraryStore
from ports.video_store import VideoStore


def get_register_video_service(request: Request) -> RegisterVideoService:
    service = getattr(request.app.state, "register_video_service", None)
    if service is None:  # 배선 누락 = 프로그래밍 오류, 사일런트 실패 금지
        raise RuntimeError("register_video_service 가 app.state 에 배선되지 않음")
    assert isinstance(service, RegisterVideoService)
    return service


def get_library_store(request: Request) -> LibraryStore:
    store = getattr(request.app.state, "library_store", None)
    if store is None:
        raise RuntimeError("library_store 가 app.state 에 배선되지 않음")
    return store  # type: ignore[no-any-return]


def get_video_store(request: Request) -> VideoStore:
    store = getattr(request.app.state, "video_store", None)
    if store is None:
        raise RuntimeError("video_store 가 app.state 에 배선되지 않음")
    return store  # type: ignore[no-any-return]


def get_chapter_store(request: Request) -> ChapterStore:
    store = getattr(request.app.state, "chapter_store", None)
    if store is None:
        raise RuntimeError("chapter_store 가 app.state 에 배선되지 않음")
    return store  # type: ignore[no-any-return]


def get_job_store(request: Request) -> JobStore:
    store = getattr(request.app.state, "job_store", None)
    if store is None:
        raise RuntimeError("job_store 가 app.state 에 배선되지 않음")
    return store  # type: ignore[no-any-return]


def get_progress_broker(request: Request) -> InMemoryProgressBroker:
    broker = getattr(request.app.state, "progress_broker", None)
    if broker is None:
        raise RuntimeError("progress_broker 가 app.state 에 배선되지 않음")
    assert isinstance(broker, InMemoryProgressBroker)
    return broker


def get_indexing_worker(request: Request) -> Callable[[str, str], None]:
    worker = getattr(request.app.state, "indexing_worker", None)
    if worker is None:
        raise RuntimeError("indexing_worker 가 app.state 에 배선되지 않음")
    return worker  # type: ignore[no-any-return]

"""FastAPI dependency provider — 라우터가 application 서비스를 받는 통로.

실제 배선은 create_app() 에서 app.state.register_video_service 에 인스턴스 1개를
저장한다. 라우터는 이 provider 를 Depends() 로 받고, 테스트는 app.dependency_overrides
로 provider 자체를 fake 로 교체한다(DB·네트워크 우회).
"""

import functools
from collections.abc import Callable
from typing import Annotated, Protocol

from fastapi import Depends, Request

from adapters.progress.broker import InMemoryProgressBroker
from application.ask_service import AskResult
from application.register_video_service import RegisterVideoService
from application.retrieve_service import RetrievedChunk, hybrid_retrieve
from ports.chapter_store import ChapterStore
from ports.embedder import Embedder
from ports.job_store import JobStore
from ports.library_store import LibraryStore
from ports.sparse_index import SparseIndex
from ports.vector_store import Source, VectorStore
from ports.video_store import VideoStore


class RetrieveService(Protocol):
    """라우터가 받는 retrieve 서비스 — 와이어링된 어댑터에 바인딩된 hybrid_retrieve 콜러블.

    호출 시그니처를 명시해, 라우터가 잘못된 인자로 부르면 mypy 가 잡도록 한다."""

    def __call__(
        self, video_id: str, query: str, *, top_k: int, source: Source
    ) -> list[RetrievedChunk]: ...


class AskService(Protocol):
    """라우터가 받는 ask 서비스 — Ask 그래프에 바인딩된 application.ask_service.ask 콜러블.

    그래프는 컴파일 비용이 있어 app.state 에 1회 캐시된 것을 partial 로 바인딩한다.
    emit 콜백은 요청별이라 라우터가 호출 시 넘긴다(SSE 큐로 델타 전달)."""

    def __call__(
        self,
        user_id: str,
        video_id: str,
        query: str,
        *,
        emit: Callable[[str], None] | None = None,
    ) -> AskResult: ...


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


def get_embedder(request: Request) -> Embedder:
    embedder = getattr(request.app.state, "embedder", None)
    if embedder is None:
        raise RuntimeError("embedder 가 app.state 에 배선되지 않음")
    return embedder  # type: ignore[no-any-return]


def get_vector_store(request: Request) -> VectorStore:
    store = getattr(request.app.state, "vector_store", None)
    if store is None:
        raise RuntimeError("vector_store 가 app.state 에 배선되지 않음")
    return store  # type: ignore[no-any-return]


def get_sparse_index(request: Request) -> SparseIndex:
    index = getattr(request.app.state, "sparse_index", None)
    if index is None:
        raise RuntimeError("sparse_index 가 app.state 에 배선되지 않음")
    return index  # type: ignore[no-any-return]


def get_retrieve_service(
    embedder: Annotated[Embedder, Depends(get_embedder)],
    vector_store: Annotated[VectorStore, Depends(get_vector_store)],
    sparse_index: Annotated[SparseIndex, Depends(get_sparse_index)],
) -> RetrieveService:
    """와이어링된 어댑터를 hybrid_retrieve 에 바인딩한 콜러블을 만든다.

    라우터가 ports(Embedder/VectorStore/SparseIndex)를 직접 만지지 않도록, 합성은 여기서
    끝내고 라우터는 service(video_id, query, top_k, source) 형태로만 호출한다."""
    return functools.partial(
        hybrid_retrieve,
        embedder=embedder,
        vector_store=vector_store,
        sparse_index=sparse_index,
    )


def get_ask_service(request: Request) -> AskService:
    """app.state 에 지연 컴파일·캐시된 Ask 그래프를 ask 에 바인딩한 콜러블을 만든다.

    그래프 컴파일·LLM 생성은 main 의 provider 가 첫 호출에 1회 수행하고 캐시한다(빈
    OPENAI_API_KEY 로 앱 import 가 깨지지 않도록 지연). 라우터는 ports·graph 를 직접 만지지
    않고 service(user_id, video_id, query, emit=...) 형태로만 호출한다."""
    provider = getattr(request.app.state, "ask_graph_provider", None)
    if provider is None:  # 배선 누락 = 프로그래밍 오류, 사일런트 실패 금지
        raise RuntimeError("ask_graph_provider 가 app.state 에 배선되지 않음")
    from application.ask_service import ask

    return functools.partial(ask, provider())

from collections.abc import Callable

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Engine, create_engine

from adapters.bm25.sparse_index import Bm25SparseIndex
from adapters.ollama.embedder import OllamaEmbedder
from adapters.openai.llm_client import OpenAILLMClient
from adapters.postgres.chapter_store import PostgresChapterStore
from adapters.postgres.job_store import PostgresJobStore
from adapters.postgres.library_store import PostgresLibraryStore
from adapters.postgres.video_store import PostgresVideoStore
from adapters.progress.broker import InMemoryProgressBroker
from adapters.qdrant.vector_store import QdrantVectorStore
from adapters.ytdlp.transcript_source import YtDlpTranscriptSource
from api.auth.jwt_verifier import build_jwks_client
from api.auth.middleware import AuthGateMiddleware
from api.config import Settings, get_settings
from api.routers import jobs as jobs_router
from api.routers import me as me_router
from api.routers import videos as videos_router
from application.indexing_pipeline import run_indexing
from application.register_video_service import RegisterVideoService
from ports.embedder import Embedder
from ports.job_store import JobStore
from ports.sparse_index import SparseIndex
from ports.transcript_source import TranscriptSource
from ports.vector_store import VectorStore
from ports.video_store import VideoStore


def _bm25_rebuild_not_wired(video_id: str) -> list[tuple[str, str]]:
    """BM25 lazy rebuild 콜백 — retrieve 미배선 단계의 명시적 실패.

    인덱싱이 build() 로 인덱스를 채우므로 같은 프로세스 생애에선 호출되지 않는다. 서버
    재시작 후 검색 시점에 필요해지며, 그 배선(VectorStore 의 chunk 텍스트 읽기)은 retrieve
    단위에서 한다. 빈 결과로 위장하지 않도록(루트 절대 규칙) 명시적으로 throw 한다."""
    raise RuntimeError(
        f"BM25 인덱스 lazy rebuild 가 아직 배선되지 않음(video_id={video_id!r}). "
        "retrieve 단위에서 VectorStore chunk 읽기를 연결해야 함."
    )


def _make_indexing_worker(
    *,
    settings: Settings,
    engine: Engine,
    transcript_source: TranscriptSource,
    embedder: Embedder,
    vector_store: VectorStore,
    sparse_index: SparseIndex,
    job_store: JobStore,
    progress_broker: InMemoryProgressBroker,
    video_store: VideoStore,
) -> Callable[[str, str], None]:
    """BackgroundTasks 가 호출할 워커를 조립한다. LLM 클라이언트는 첫 실행 때 지연 생성
    (빈 OPENAI_API_KEY 로는 OpenAI 생성자가 즉시 실패하므로 app import 시점엔 안 만든다).
    duration 은 video 행에서 읽어 run_indexing 에 넘긴다."""
    chapter_store = PostgresChapterStore(engine)
    llm_cache: dict[str, OpenAILLMClient] = {}

    def _llm() -> OpenAILLMClient:
        if "client" not in llm_cache:
            llm_cache["client"] = OpenAILLMClient.from_api_key(
                settings.OPENAI_API_KEY, model=settings.OPENAI_CHAT_MODEL
            )
        return llm_cache["client"]

    def worker(job_id: str, video_id: str) -> None:
        video = video_store.get(video_id)
        if video is None:  # job 은 video 에 FK — 정상 흐름엔 없음. 사일런트 금지 → 명시적 throw.
            raise RuntimeError(f"인덱싱 워커가 video 를 찾지 못함: video_id={video_id!r}")
        run_indexing(
            job_id,
            video_id,
            video.duration_sec,
            transcript_source=transcript_source,
            llm=_llm(),
            chapter_store=chapter_store,
            embedder=embedder,
            vector_store=vector_store,
            sparse_index=sparse_index,
            video_store=video_store,
            job_store=job_store,
            progress=progress_broker,
        )

    return worker


def create_app() -> FastAPI:
    settings = get_settings()
    jwks_client = build_jwks_client(settings.SUPABASE_URL)
    # SQLAlchemy create_engine 은 lazy(즉시 연결 안 함). 실제 쿼리 시점에 연결.
    engine = create_engine(settings.DATABASE_URL)
    library_store = PostgresLibraryStore(engine)
    video_store = PostgresVideoStore(engine)
    job_store = PostgresJobStore(engine)
    chapter_store = PostgresChapterStore(engine)
    progress_broker = InMemoryProgressBroker()
    transcript_source = YtDlpTranscriptSource()  # 메타·자막 fetch 를 register·worker 가 공유
    # 임베딩·벡터·희소 인덱스 어댑터(클라이언트는 URL 만으로 생성 — 호출 시점에 연결).
    embedder = OllamaEmbedder.from_url(
        settings.OLLAMA_URL, model=settings.EMBEDDING_MODEL, dim=settings.EMBEDDING_DIM
    )
    vector_store = QdrantVectorStore.from_url(
        settings.QDRANT_URL, collection=settings.QDRANT_COLLECTION, dim=settings.EMBEDDING_DIM
    )
    # BM25 는 영상별 in-memory 인덱스 1개를 프로세스 생애 동안 공유한다(인덱싱이 채우고
    # retrieve 가 읽음). lazy rebuild 배선은 retrieve 단위에서.
    sparse_index = Bm25SparseIndex(chunk_text_provider=_bm25_rebuild_not_wired)
    register_video_service = RegisterVideoService(
        video_store=video_store,
        job_store=job_store,
        library_store=library_store,
        transcript_source=transcript_source,
    )
    indexing_worker = _make_indexing_worker(
        settings=settings,
        engine=engine,
        transcript_source=transcript_source,
        embedder=embedder,
        vector_store=vector_store,
        sparse_index=sparse_index,
        job_store=job_store,
        progress_broker=progress_broker,
        video_store=video_store,
    )

    app = FastAPI(title="TubeNote API")
    app.state.engine = engine
    app.state.register_video_service = register_video_service
    app.state.library_store = library_store
    app.state.video_store = video_store
    app.state.job_store = job_store
    app.state.chapter_store = chapter_store
    app.state.progress_broker = progress_broker
    app.state.indexing_worker = indexing_worker
    # retrieve(B6) 가 동일 인스턴스를 재사용한다 — 특히 BM25 in-memory 인덱스는 인덱싱이
    # 채운 그 객체를 검색이 그대로 읽어야 한다.
    app.state.embedder = embedder
    app.state.vector_store = vector_store
    app.state.sparse_index = sparse_index

    app.add_middleware(
        AuthGateMiddleware,
        jwks_client=jwks_client,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.FRONTEND_ORIGIN],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(me_router.router)
    app.include_router(videos_router.router)
    app.include_router(jobs_router.router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()

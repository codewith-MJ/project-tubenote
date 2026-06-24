from collections.abc import Callable

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.graph.state import CompiledStateGraph
from sqlalchemy import Engine, create_engine

from adapters.bm25.sparse_index import Bm25SparseIndex
from adapters.cohere.reranker import CohereReranker
from adapters.huggingface.embedder import HuggingFaceEmbedder
from adapters.openai.llm_client import OpenAILLMClient
from adapters.postgres.ask_history_store import PostgresAskHistoryStore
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
from api.errors import register_exception_handlers
from api.routers import ask as ask_router
from api.routers import ask_history as ask_history_router
from api.routers import jobs as jobs_router
from api.routers import me as me_router
from api.routers import videos as videos_router
from api.tracing import init_tracing
from application.indexing_pipeline import run_indexing
from application.register_video_service import RegisterVideoService
from graph.build import build_ask_graph
from graph.state import AgentState
from ports.embedder import Embedder
from ports.job_store import JobStore
from ports.reranker import Reranker
from ports.sparse_index import SparseIndex
from ports.transcript_source import TranscriptSource
from ports.vector_store import VectorStore
from ports.video_store import VideoStore


def _make_embedder(settings: Settings) -> Embedder:
    """EMBEDDING_RUNTIME 에 따라 임베더 어댑터를 선택한다(ADR 0014). 로컬 dev=ollama,
    배포=huggingface(호스팅 추론으로 무거운 로컬 모델을 박스에서 분리). 알 수 없는 값은
    사일런트 폴백 없이 명시적으로 실패한다(루트 절대 규칙)."""
    runtime = settings.EMBEDDING_RUNTIME
    if runtime == "ollama":
        # ollama 는 optional 그룹 local 에만 있다(배포는 미설치). 최상위가 아닌 분기 내부에서
        # import 해, huggingface 런타임으로 띄우는 얇은 배포 박스가 ollama 부재로 죽지 않게 한다.
        from adapters.ollama.embedder import OllamaEmbedder

        return OllamaEmbedder.from_url(
            settings.OLLAMA_URL, model=settings.EMBEDDING_MODEL, dim=settings.EMBEDDING_DIM
        )
    if runtime == "huggingface":
        return HuggingFaceEmbedder.from_token(
            settings.HF_API_KEY, model=settings.HF_EMBEDDING_MODEL, dim=settings.EMBEDDING_DIM
        )
    raise ValueError(f"알 수 없는 EMBEDDING_RUNTIME: {runtime!r} (ollama|huggingface)")


def _make_reranker(settings: Settings) -> Reranker:
    """RERANKER_RUNTIME 에 따라 리랭커 어댑터를 선택한다(ADR 0014). 로컬 dev=sentence_transformers
    (인프로세스 cross-encoder), 배포=cohere(호스팅 추론으로 무거운 로컬 모델을 박스에서 분리).
    알 수 없는 값은 사일런트 폴백 없이 명시적으로 실패한다(루트 절대 규칙)."""
    runtime = settings.RERANKER_RUNTIME
    if runtime == "sentence_transformers":
        # sentence-transformers(→torch) 는 optional 그룹 local 에만 있다(배포는 미설치). 최상위가
        # 아닌 분기 내부에서 import 해, cohere 런타임으로 띄우는 얇은 배포 박스가 죽지 않게 한다.
        from adapters.sentence_transformers.reranker import SentenceTransformersReranker

        return SentenceTransformersReranker.from_model_name(
            settings.RERANKER_MODEL, device=settings.RERANKER_DEVICE
        )
    if runtime == "cohere":
        return CohereReranker.from_api_key(
            settings.COHERE_API_KEY, model=settings.COHERE_RERANK_MODEL
        )
    raise ValueError(f"알 수 없는 RERANKER_RUNTIME: {runtime!r} (sentence_transformers|cohere)")


def _make_bm25_rebuild(vector_store: VectorStore) -> Callable[[str], list[tuple[str, str]]]:
    """BM25 SparseIndex 의 lazy rebuild 콜백 — caption chunk 텍스트를 VectorStore 에서 읽는다.

    인덱싱이 build() 로 인메모리 인덱스를 채우므로 같은 프로세스 생애에선 호출되지 않는다.
    서버 재시작 후 첫 검색 시점에 인덱스가 비어 호출되며, Qdrant 에 적재된 caption chunk
    전체를 (chunk_id, text) 로 돌려줘 BM25 를 재구성한다. provider 예외는 전파한다(SparseIndex
    가 빈 결과로 위장하지 않음 — 루트 절대 규칙)."""

    def rebuild(video_id: str) -> list[tuple[str, str]]:
        return vector_store.list_chunk_texts(video_id, source="caption")

    return rebuild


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


def _make_ask_graph_provider(
    *,
    settings: Settings,
    embedder: Embedder,
    vector_store: VectorStore,
    sparse_index: SparseIndex,
) -> Callable[[], CompiledStateGraph[AgentState]]:
    """Ask 그래프를 지연 컴파일·캐시하는 provider 를 만든다. LLM 클라이언트와 reranker 는 첫 호출
    때 지연 생성한다(LLM 은 빈 OPENAI_API_KEY 로 생성자가 즉시 실패하고, reranker 의 로컬 기본값은
    torch+모델을 로드해 무거우므로 app import 시점엔 둘 다 안 만든다). 그래프 컴파일 비용을 매
    요청마다 치르지 않도록 1회 빌드 후 캐시한다."""
    cache: dict[str, CompiledStateGraph[AgentState]] = {}

    def provider() -> CompiledStateGraph[AgentState]:
        if "graph" not in cache:
            llm = OpenAILLMClient.from_api_key(
                settings.OPENAI_API_KEY, model=settings.OPENAI_CHAT_MODEL
            )
            reranker = _make_reranker(settings)
            cache["graph"] = build_ask_graph(
                embedder=embedder,
                vector_store=vector_store,
                sparse_index=sparse_index,
                llm=llm,
                reranker=reranker,
            )
        return cache["graph"]

    return provider


def create_app() -> FastAPI:
    settings = get_settings()
    # LangSmith 트레이싱 스위치를 os.environ 으로 반영(ADR 0013) — 그래프·어댑터 생성 전에 확정해야
    # 자동계측이 첫 빌드부터 적용된다. 키 없으면 no-op.
    init_tracing(settings)
    jwks_client = build_jwks_client(settings.SUPABASE_URL)
    # SQLAlchemy create_engine 은 lazy(즉시 연결 안 함). 실제 쿼리 시점에 연결.
    # pool_pre_ping: 풀에서 연결을 꺼낼 때마다 가벼운 SELECT 1 로 살아 있는지 확인하고,
    # 죽었으면 투명하게 새 연결로 교체한다. Supabase 가 유휴 연결을 닫으면 풀에 남은 죽은
    # 연결을 재사용해 "server closed the connection unexpectedly" 로 간헐 실패하던 것을 막는다.
    # pool_recycle: 서버 타임아웃에 닿기 전(30분) 선제 폐기해 같은 문제를 한 겹 더 방지.
    engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True, pool_recycle=1800)
    library_store = PostgresLibraryStore(engine)
    video_store = PostgresVideoStore(engine)
    job_store = PostgresJobStore(engine)
    chapter_store = PostgresChapterStore(engine)
    ask_history_store = PostgresAskHistoryStore(engine)
    progress_broker = InMemoryProgressBroker()
    transcript_source = YtDlpTranscriptSource()  # 메타·자막 fetch 를 register·worker 가 공유
    # 임베딩·벡터·희소 인덱스 어댑터(클라이언트는 URL/토큰 만으로 생성 — 호출 시점에 연결).
    embedder = _make_embedder(settings)
    vector_store = QdrantVectorStore.from_url(
        settings.QDRANT_URL,
        collection=settings.QDRANT_COLLECTION,
        dim=settings.EMBEDDING_DIM,
        api_key=settings.QDRANT_API_KEY or None,
    )
    # BM25 는 영상별 in-memory 인덱스 1개를 프로세스 생애 동안 공유한다(인덱싱이 채우고
    # retrieve 가 읽음). lazy rebuild 배선은 retrieve 단위에서.
    sparse_index = Bm25SparseIndex(chunk_text_provider=_make_bm25_rebuild(vector_store))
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
    # 도메인·HTTP·검증·예상외 예외 → 표준 최상위 에러 응답(#36). 라우터는 도메인 예외 throw 만 한다.
    register_exception_handlers(app)
    app.state.engine = engine
    app.state.register_video_service = register_video_service
    app.state.library_store = library_store
    app.state.video_store = video_store
    app.state.job_store = job_store
    app.state.chapter_store = chapter_store
    app.state.ask_history_store = ask_history_store
    app.state.progress_broker = progress_broker
    app.state.indexing_worker = indexing_worker
    # Ask(#7) 그래프는 지연 컴파일·캐시 — 첫 /ask 요청에서 LLM 생성 + 그래프 빌드.
    # BM25 in-memory 인덱스는 인덱싱 워커와 Ask 그래프가 같은 sparse_index 인스턴스를
    # 클로저로 공유한다(인덱싱이 채운 그 객체를 검색이 그대로 읽음).
    app.state.ask_graph_provider = _make_ask_graph_provider(
        settings=settings,
        embedder=embedder,
        vector_store=vector_store,
        sparse_index=sparse_index,
    )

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
    app.include_router(ask_router.router)
    app.include_router(ask_history_router.router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()

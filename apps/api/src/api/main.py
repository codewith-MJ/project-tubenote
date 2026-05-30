from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import create_engine

from adapters.postgres.job_store import PostgresJobStore
from adapters.postgres.library_store import PostgresLibraryStore
from adapters.postgres.video_store import PostgresVideoStore
from adapters.progress.broker import InMemoryProgressBroker
from adapters.ytdlp.transcript_source import YtDlpTranscriptSource
from api.auth.jwt_verifier import build_jwks_client
from api.auth.middleware import AuthGateMiddleware
from api.config import get_settings
from api.routers import jobs as jobs_router
from api.routers import me as me_router
from api.routers import videos as videos_router
from application.register_video_service import RegisterVideoService


def create_app() -> FastAPI:
    settings = get_settings()
    jwks_client = build_jwks_client(settings.SUPABASE_URL)
    # SQLAlchemy create_engine 은 lazy(즉시 연결 안 함). 실제 쿼리 시점에 연결.
    engine = create_engine(settings.DATABASE_URL)
    library_store = PostgresLibraryStore(engine)
    video_store = PostgresVideoStore(engine)
    job_store = PostgresJobStore(engine)
    progress_broker = InMemoryProgressBroker()
    register_video_service = RegisterVideoService(
        video_store=video_store,
        job_store=job_store,
        library_store=library_store,
        transcript_source=YtDlpTranscriptSource(),
    )

    app = FastAPI(title="TubeNote API")
    app.state.engine = engine
    app.state.register_video_service = register_video_service
    app.state.library_store = library_store
    app.state.video_store = video_store
    app.state.job_store = job_store
    app.state.progress_broker = progress_broker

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

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.auth.jwt_verifier import build_jwks_client
from api.auth.middleware import AuthGateMiddleware
from api.config import get_settings
from api.routers import me as me_router


def create_app() -> FastAPI:
    settings = get_settings()
    jwks_client = build_jwks_client(settings.SUPABASE_URL)

    app = FastAPI(title="TubeNote API")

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

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()

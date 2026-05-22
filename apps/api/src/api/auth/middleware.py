from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from api.auth.jwt_verifier import (
    ExpiredTokenError,
    InvalidTokenError,
    JWKSClient,
    verify_jwt,
)

PUBLIC_PATHS: frozenset[str] = frozenset({"/health", "/docs", "/openapi.json", "/redoc"})


class AuthGateMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app: ASGIApp,
        *,
        jwks_client: JWKSClient,
        audience: str = "authenticated",
    ) -> None:
        super().__init__(app)
        self._jwks_client = jwks_client
        self._audience = audience

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request.state.user = None

        if request.url.path in PUBLIC_PATHS:
            return await call_next(request)

        header = request.headers.get("Authorization")
        if header and header.lower().startswith("bearer "):
            token = header.split(" ", 1)[1].strip()
            try:
                request.state.user = verify_jwt(
                    token,
                    jwks_client=self._jwks_client,
                    audience=self._audience,
                )
            except (ExpiredTokenError, InvalidTokenError):
                request.state.user = None

        return await call_next(request)

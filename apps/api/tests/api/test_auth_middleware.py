from typing import Annotated, Any

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from api.auth.dependencies import get_current_user
from api.auth.jwt_verifier import JWKSClient
from api.auth.middleware import AuthGateMiddleware

TEST_AUDIENCE = "authenticated"


def _build_app(jwks_client: JWKSClient) -> FastAPI:
    app = FastAPI()
    app.add_middleware(AuthGateMiddleware, jwks_client=jwks_client, audience=TEST_AUDIENCE)

    @app.get("/protected")
    def protected(
        user: Annotated[dict[str, Any], Depends(get_current_user)],
    ) -> dict[str, Any]:
        return {"sub": user["sub"]}

    return app


def test_valid_jwt_passes_and_exposes_user(stub_jwks_client: JWKSClient, valid_token: str) -> None:
    client = TestClient(_build_app(stub_jwks_client))
    res = client.get("/protected", headers={"Authorization": f"Bearer {valid_token}"})
    assert res.status_code == 200
    assert res.json() == {"sub": "user-1"}


def test_expired_jwt_returns_401_auth_required(
    stub_jwks_client: JWKSClient, expired_token: str
) -> None:
    client = TestClient(_build_app(stub_jwks_client))
    res = client.get("/protected", headers={"Authorization": f"Bearer {expired_token}"})
    assert res.status_code == 401
    assert res.json()["detail"]["error_code"] == "auth_required"
    assert res.json()["detail"]["retryable"] is False


def test_forged_jwt_returns_401_auth_required(
    stub_jwks_client: JWKSClient, forged_token: str
) -> None:
    client = TestClient(_build_app(stub_jwks_client))
    res = client.get("/protected", headers={"Authorization": f"Bearer {forged_token}"})
    assert res.status_code == 401
    assert res.json()["detail"]["error_code"] == "auth_required"


def test_missing_authorization_returns_401_auth_required(
    stub_jwks_client: JWKSClient,
) -> None:
    client = TestClient(_build_app(stub_jwks_client))
    res = client.get("/protected")
    assert res.status_code == 401
    assert res.json()["detail"]["error_code"] == "auth_required"

from typing import Annotated, Any

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from api.auth.dependencies import get_current_user
from api.auth.middleware import AuthGateMiddleware

TEST_SECRET = "test-jwt-secret-test-jwt-secret-32b"
TEST_AUDIENCE = "authenticated"


def _build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(AuthGateMiddleware, secret=TEST_SECRET, audience=TEST_AUDIENCE)

    @app.get("/protected")
    def protected(
        user: Annotated[dict[str, Any], Depends(get_current_user)],
    ) -> dict[str, Any]:
        return {"sub": user["sub"]}

    return app


def test_valid_jwt_passes_and_exposes_user(valid_token: str) -> None:
    client = TestClient(_build_app())
    res = client.get("/protected", headers={"Authorization": f"Bearer {valid_token}"})
    assert res.status_code == 200
    assert res.json() == {"sub": "user-1"}


def test_expired_jwt_returns_401_auth_required(expired_token: str) -> None:
    client = TestClient(_build_app())
    res = client.get("/protected", headers={"Authorization": f"Bearer {expired_token}"})
    assert res.status_code == 401
    assert res.json()["detail"]["error_code"] == "auth_required"
    assert res.json()["detail"]["retryable"] is False


def test_forged_jwt_returns_401_auth_required(forged_token: str) -> None:
    client = TestClient(_build_app())
    res = client.get("/protected", headers={"Authorization": f"Bearer {forged_token}"})
    assert res.status_code == 401
    assert res.json()["detail"]["error_code"] == "auth_required"


def test_missing_authorization_returns_401_auth_required() -> None:
    client = TestClient(_build_app())
    res = client.get("/protected")
    assert res.status_code == 401
    assert res.json()["detail"]["error_code"] == "auth_required"

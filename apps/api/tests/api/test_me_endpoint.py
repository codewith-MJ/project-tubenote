from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from api.main import create_app


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def test_me_returns_user_id_and_email_for_valid_token(
    client: TestClient,
    token_factory: Callable[..., str],
) -> None:
    token = token_factory(sub="user-42", email="alice@example.com")

    res = client.get("/me", headers={"Authorization": f"Bearer {token}"})

    assert res.status_code == 200
    assert res.json() == {"user_id": "user-42", "email": "alice@example.com"}


def test_me_returns_401_when_authorization_missing(client: TestClient) -> None:
    res = client.get("/me")

    assert res.status_code == 401
    assert res.json()["detail"]["error_code"] == "auth_required"
    assert res.json()["detail"]["retryable"] is False

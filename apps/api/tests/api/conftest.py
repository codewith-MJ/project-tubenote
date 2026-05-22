import time
from collections.abc import Callable, Iterator
from typing import Any

import jwt
import pytest

from api.config import get_settings

TEST_SECRET = "test-jwt-secret-test-jwt-secret-32b"
TEST_AUDIENCE = "authenticated"


@pytest.fixture(autouse=True)
def _override_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("SUPABASE_URL", "https://test.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "test-anon-key")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", TEST_SECRET)
    monkeypatch.setenv("FRONTEND_ORIGIN", "http://localhost:3000")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _encode(payload: dict[str, Any], secret: str = TEST_SECRET) -> str:
    return jwt.encode(payload, secret, algorithm="HS256")


@pytest.fixture
def valid_token() -> str:
    now = int(time.time())
    return _encode({"sub": "user-1", "aud": TEST_AUDIENCE, "iat": now, "exp": now + 3600})


@pytest.fixture
def expired_token() -> str:
    now = int(time.time())
    return _encode({"sub": "user-1", "aud": TEST_AUDIENCE, "iat": now - 7200, "exp": now - 3600})


@pytest.fixture
def token_factory() -> Callable[..., str]:
    def _make(
        *,
        sub: str = "user-1",
        email: str = "user@example.com",
        expires_in: int = 3600,
    ) -> str:
        now = int(time.time())
        return _encode(
            {
                "sub": sub,
                "email": email,
                "aud": TEST_AUDIENCE,
                "iat": now,
                "exp": now + expires_in,
            }
        )

    return _make


@pytest.fixture
def forged_token() -> str:
    now = int(time.time())
    return _encode(
        {"sub": "user-1", "aud": TEST_AUDIENCE, "iat": now, "exp": now + 3600},
        secret="forged-secret-forged-secret-forged-32",
    )

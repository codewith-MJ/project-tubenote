import os
import time
from collections.abc import Callable, Iterator
from typing import Any

os.environ.setdefault("SUPABASE_URL", "https://test.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "test-anon-key")
os.environ.setdefault("FRONTEND_ORIGIN", "http://localhost:3000")

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ec import (
    EllipticCurvePrivateKey,
    EllipticCurvePublicKey,
)

from api.config import get_settings

TEST_AUDIENCE = "authenticated"


class _StubSigningKey:
    def __init__(self, key: Any) -> None:
        self.key = key


class _StubJWKSClient:
    def __init__(self, public_key: Any) -> None:
        self._public_key = public_key

    def get_signing_key_from_jwt(self, token: str) -> _StubSigningKey:
        return _StubSigningKey(self._public_key)


def _encode_es256(payload: dict[str, Any], private_key: EllipticCurvePrivateKey) -> str:
    return jwt.encode(payload, private_key, algorithm="ES256")


@pytest.fixture(scope="session")
def _es256_keypair() -> tuple[EllipticCurvePrivateKey, EllipticCurvePublicKey]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    return private_key, private_key.public_key()


@pytest.fixture
def stub_jwks_client(
    _es256_keypair: tuple[EllipticCurvePrivateKey, EllipticCurvePublicKey],
) -> _StubJWKSClient:
    return _StubJWKSClient(_es256_keypair[1])


@pytest.fixture(autouse=True)
def _override_settings(
    monkeypatch: pytest.MonkeyPatch,
    stub_jwks_client: _StubJWKSClient,
) -> Iterator[None]:
    monkeypatch.setenv("SUPABASE_URL", "https://test.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "test-anon-key")
    monkeypatch.setenv("FRONTEND_ORIGIN", "http://localhost:3000")
    monkeypatch.setattr("api.main.build_jwks_client", lambda _url: stub_jwks_client)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def valid_token(
    _es256_keypair: tuple[EllipticCurvePrivateKey, EllipticCurvePublicKey],
) -> str:
    private_key, _ = _es256_keypair
    now = int(time.time())
    return _encode_es256(
        {"sub": "user-1", "aud": TEST_AUDIENCE, "iat": now, "exp": now + 3600},
        private_key,
    )


@pytest.fixture
def expired_token(
    _es256_keypair: tuple[EllipticCurvePrivateKey, EllipticCurvePublicKey],
) -> str:
    private_key, _ = _es256_keypair
    now = int(time.time())
    return _encode_es256(
        {"sub": "user-1", "aud": TEST_AUDIENCE, "iat": now - 7200, "exp": now - 3600},
        private_key,
    )


@pytest.fixture
def token_factory(
    _es256_keypair: tuple[EllipticCurvePrivateKey, EllipticCurvePublicKey],
) -> Callable[..., str]:
    private_key, _ = _es256_keypair

    def _make(
        *,
        sub: str = "user-1",
        email: str = "user@example.com",
        expires_in: int = 3600,
    ) -> str:
        now = int(time.time())
        return _encode_es256(
            {
                "sub": sub,
                "email": email,
                "aud": TEST_AUDIENCE,
                "iat": now,
                "exp": now + expires_in,
            },
            private_key,
        )

    return _make


@pytest.fixture
def forged_token() -> str:
    forged_private = ec.generate_private_key(ec.SECP256R1())
    now = int(time.time())
    return _encode_es256(
        {"sub": "user-1", "aud": TEST_AUDIENCE, "iat": now, "exp": now + 3600},
        forged_private,
    )

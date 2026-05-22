import time
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ec import (
    EllipticCurvePrivateKey,
    EllipticCurvePublicKey,
)

from api.auth.jwt_verifier import (
    ExpiredTokenError,
    InvalidTokenError,
    verify_jwt,
)

AUDIENCE = "authenticated"


class _StubKey:
    def __init__(self, key: Any) -> None:
        self.key = key


class _StubJWKSClient:
    def __init__(self, public_key: Any) -> None:
        self._public_key = public_key

    def get_signing_key_from_jwt(self, token: str) -> _StubKey:
        return _StubKey(self._public_key)


@pytest.fixture
def es256_keypair() -> tuple[EllipticCurvePrivateKey, EllipticCurvePublicKey]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    return private_key, private_key.public_key()


@pytest.fixture
def jwks_client(
    es256_keypair: tuple[EllipticCurvePrivateKey, EllipticCurvePublicKey],
) -> _StubJWKSClient:
    return _StubJWKSClient(es256_keypair[1])


def _encode_es256(payload: dict[str, Any], private_key: EllipticCurvePrivateKey) -> str:
    return jwt.encode(payload, private_key, algorithm="ES256")


def test_verify_jwt_returns_payload_on_valid_token(
    es256_keypair: tuple[EllipticCurvePrivateKey, EllipticCurvePublicKey],
    jwks_client: _StubJWKSClient,
) -> None:
    private_key, _ = es256_keypair
    now = int(time.time())
    token = _encode_es256(
        {"sub": "user-1", "aud": AUDIENCE, "iat": now, "exp": now + 3600},
        private_key,
    )
    payload = verify_jwt(token, jwks_client=jwks_client, audience=AUDIENCE)
    assert payload["sub"] == "user-1"
    assert payload["aud"] == AUDIENCE


def test_verify_jwt_raises_expired_on_expired_token(
    es256_keypair: tuple[EllipticCurvePrivateKey, EllipticCurvePublicKey],
    jwks_client: _StubJWKSClient,
) -> None:
    private_key, _ = es256_keypair
    now = int(time.time())
    token = _encode_es256(
        {"sub": "user-1", "aud": AUDIENCE, "iat": now - 7200, "exp": now - 3600},
        private_key,
    )
    with pytest.raises(ExpiredTokenError):
        verify_jwt(token, jwks_client=jwks_client, audience=AUDIENCE)


def test_verify_jwt_raises_invalid_on_wrong_key(jwks_client: _StubJWKSClient) -> None:
    other_private = ec.generate_private_key(ec.SECP256R1())
    now = int(time.time())
    token = _encode_es256(
        {"sub": "user-1", "aud": AUDIENCE, "iat": now, "exp": now + 3600},
        other_private,
    )
    with pytest.raises(InvalidTokenError):
        verify_jwt(token, jwks_client=jwks_client, audience=AUDIENCE)


def test_verify_jwt_raises_invalid_on_wrong_audience(
    es256_keypair: tuple[EllipticCurvePrivateKey, EllipticCurvePublicKey],
    jwks_client: _StubJWKSClient,
) -> None:
    private_key, _ = es256_keypair
    now = int(time.time())
    token = _encode_es256(
        {"sub": "user-1", "aud": "other-aud", "iat": now, "exp": now + 3600},
        private_key,
    )
    with pytest.raises(InvalidTokenError):
        verify_jwt(token, jwks_client=jwks_client, audience=AUDIENCE)


def test_verify_jwt_rejects_none_algorithm(jwks_client: _StubJWKSClient) -> None:
    now = int(time.time())
    token = jwt.encode(
        {"sub": "user-1", "aud": AUDIENCE, "iat": now, "exp": now + 3600},
        key="",
        algorithm="none",
    )
    with pytest.raises(InvalidTokenError):
        verify_jwt(token, jwks_client=jwks_client, audience=AUDIENCE)


def test_verify_jwt_rejects_hs256(jwks_client: _StubJWKSClient) -> None:
    now = int(time.time())
    token = jwt.encode(
        {"sub": "user-1", "aud": AUDIENCE, "iat": now, "exp": now + 3600},
        "shared-secret-shared-secret-shared-secret",
        algorithm="HS256",
    )
    with pytest.raises(InvalidTokenError):
        verify_jwt(token, jwks_client=jwks_client, audience=AUDIENCE)

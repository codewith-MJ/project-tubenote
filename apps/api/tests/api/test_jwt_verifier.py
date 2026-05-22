import time

import jwt
import pytest

from api.auth.jwt_verifier import (
    ExpiredTokenError,
    InvalidTokenError,
    verify_jwt,
)

SECRET = "test-secret-test-secret-test-secret-32"
OTHER_SECRET = "other-secret-other-secret-other-secret-32"
AUDIENCE = "authenticated"


def _encode(payload: dict, secret: str = SECRET) -> str:
    return jwt.encode(payload, secret, algorithm="HS256")


def test_verify_jwt_returns_payload_on_valid_token() -> None:
    now = int(time.time())
    token = _encode({"sub": "user-1", "aud": AUDIENCE, "iat": now, "exp": now + 3600})
    payload = verify_jwt(token, secret=SECRET, audience=AUDIENCE)
    assert payload["sub"] == "user-1"
    assert payload["aud"] == AUDIENCE


def test_verify_jwt_raises_expired_on_expired_token() -> None:
    now = int(time.time())
    token = _encode({"sub": "user-1", "aud": AUDIENCE, "iat": now - 7200, "exp": now - 3600})
    with pytest.raises(ExpiredTokenError):
        verify_jwt(token, secret=SECRET, audience=AUDIENCE)


def test_verify_jwt_raises_invalid_on_bad_signature() -> None:
    now = int(time.time())
    token = _encode(
        {"sub": "user-1", "aud": AUDIENCE, "iat": now, "exp": now + 3600},
        secret=OTHER_SECRET,
    )
    with pytest.raises(InvalidTokenError):
        verify_jwt(token, secret=SECRET, audience=AUDIENCE)


def test_verify_jwt_raises_invalid_on_wrong_audience() -> None:
    now = int(time.time())
    token = _encode({"sub": "user-1", "aud": "other-aud", "iat": now, "exp": now + 3600})
    with pytest.raises(InvalidTokenError):
        verify_jwt(token, secret=SECRET, audience=AUDIENCE)

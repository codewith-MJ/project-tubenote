from typing import Any, Protocol

import jwt
from jwt import PyJWKClient
from jwt.exceptions import ExpiredSignatureError, PyJWTError

ALLOWED_ALGORITHMS: list[str] = ["ES256", "RS256"]


class InvalidTokenError(Exception):
    """JWT 서명/형식/audience/알고리즘 오류."""


class ExpiredTokenError(Exception):
    """JWT 만료."""


class _SigningKey(Protocol):
    key: Any


class JWKSClient(Protocol):
    def get_signing_key_from_jwt(self, token: str) -> _SigningKey: ...


def build_jwks_client(supabase_url: str) -> PyJWKClient:
    jwks_uri = f"{supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
    return PyJWKClient(jwks_uri, lifespan=3600)


def verify_jwt(
    token: str,
    *,
    jwks_client: JWKSClient,
    audience: str,
) -> dict[str, Any]:
    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token)
        payload: dict[str, Any] = jwt.decode(
            token,
            signing_key.key,
            algorithms=ALLOWED_ALGORITHMS,
            audience=audience,
            options={
                "verify_aud": True,
                "verify_exp": True,
                "verify_signature": True,
            },
        )
    except ExpiredSignatureError as exc:
        raise ExpiredTokenError(str(exc)) from exc
    except PyJWTError as exc:
        raise InvalidTokenError(str(exc)) from exc
    return payload

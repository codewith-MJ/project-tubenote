from typing import Any

import jwt
from jwt.exceptions import ExpiredSignatureError, PyJWTError


class InvalidTokenError(Exception):
    """JWT 서명/형식/audience 오류."""


class ExpiredTokenError(Exception):
    """JWT 만료."""


def verify_jwt(token: str, *, secret: str, audience: str) -> dict[str, Any]:
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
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

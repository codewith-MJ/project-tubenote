from typing import Any

from fastapi import HTTPException, Request, status


def get_current_user(request: Request) -> dict[str, Any]:
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error_code": "auth_required",
                "message": "Authentication required.",
                "retryable": False,
            },
        )
    return user  # type: ignore[no-any-return]

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from api.auth.dependencies import get_current_user
from api.schemas.auth import MeResponse

router = APIRouter()


@router.get("/me", response_model=MeResponse)
def get_me(
    user: Annotated[dict[str, Any], Depends(get_current_user)],
) -> MeResponse:
    return MeResponse(user_id=user["sub"], email=user["email"])

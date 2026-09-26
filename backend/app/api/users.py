"""
Example protected API routes (require authentication).
"""

from fastapi import APIRouter

from app.core.auth_deps import ActiveUserDep
from app.schemas.auth import UserResponse

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserResponse, summary="Current user profile")
async def users_me(current_user: ActiveUserDep) -> UserResponse:
    return UserResponse.model_validate(current_user)

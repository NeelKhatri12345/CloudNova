"""
Authentication API routes.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.core.auth_deps import ActiveUserDep, AuthServiceDep, get_auth_service
from app.schemas.auth import (
    RefreshTokenRequest,
    TokenResponse,
    UserLogin,
    UserRegister,
    UserResponse,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user",
)
async def register(
    body: UserRegister,
    auth: AuthServiceDep,
) -> UserResponse:
    return await auth.register(body)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Login with email and password (JSON)",
)
async def login(
    body: UserLogin,
    auth: AuthServiceDep,
) -> TokenResponse:
    return await auth.login(body)


@router.post(
    "/token",
    response_model=TokenResponse,
    summary="OAuth2 token endpoint (form login for OpenAPI Authorize)",
)
async def login_oauth2_form(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    auth: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    return await auth.login(UserLogin(email=form.username, password=form.password))


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Refresh access token",
)
async def refresh_token(
    body: RefreshTokenRequest,
    auth: AuthServiceDep,
) -> TokenResponse:
    return await auth.refresh_tokens(body.refresh_token)


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Current authenticated user (protected)",
)
async def read_current_user(
    current_user: ActiveUserDep,
) -> UserResponse:
    return UserResponse.model_validate(current_user)

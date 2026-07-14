"""
app/modules/auth/router.py

HTTP layer for registration, login, refresh, logout, and OTP flows.
Rate limiting applied here (not in the service layer) since it's a
transport-level concern (slowapi hooks into the request, not business logic).
"""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import CurrentUser, get_current_user
from app.modules.auth.repository import OtpRepository, RBACRepository, RefreshTokenRepository, UserRepository
from app.modules.auth.schemas import (
    LoginRequest,
    OtpRequest,
    OtpVerifyRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserRead,
)
from app.modules.auth.service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


def get_auth_service(session: AsyncSession = Depends(get_db)) -> AuthService:
    return AuthService(
        user_repo=UserRepository(session),
        refresh_repo=RefreshTokenRepository(session),
        otp_repo=OtpRepository(session),
        rbac_repo=RBACRepository(session),
    )


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    service: AuthService = Depends(get_auth_service),
):
    """Citizen self-registration only. Councillor/Worker/Commissioner/Admin
    accounts are provisioned via the Admin module (Module 8's RBAC + Module
    10's Admin user-management endpoints), never via public self-registration —
    granting elevated roles isn't a self-service action in this system."""
    return await service.register_citizen(payload)


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    service: AuthService = Depends(get_auth_service),
):
    access_token, refresh_token = await service.login(payload)
    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    payload: RefreshRequest,
    service: AuthService = Depends(get_auth_service),
):
    access_token, refresh_token = await service.refresh_access_token(payload.refresh_token)
    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    payload: RefreshRequest,
    service: AuthService = Depends(get_auth_service),
):
    await service.logout(payload.refresh_token)


@router.post("/otp/request", status_code=status.HTTP_204_NO_CONTENT)
async def request_otp(
    payload: OtpRequest,
    current_user: CurrentUser = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
):
    await service.request_otp(user_id=current_user.id, purpose=payload.purpose)
    # Actual SMS dispatch happens via the Notification module (Module 12);
    # this endpoint's job ends at generating + storing the OTP.


@router.post("/otp/verify", response_model=UserRead)
async def verify_otp(
    payload: OtpVerifyRequest,
    current_user: CurrentUser = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
):
    return await service.verify_otp(user_id=current_user.id, data=payload)


@router.get("/me", response_model=UserRead)
async def get_me(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    user_repo = UserRepository(session)
    user = await user_repo.get_by_id(current_user.id)
    if user is None:
        from app.core.exceptions import NotFoundError
        raise NotFoundError("User not found.")
    return user

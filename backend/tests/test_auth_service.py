"""
tests/test_auth_service.py

Unit tests for AuthService against fake repositories (tests/conftest_auth.py).
Covers: duplicate registration rejection, login success/failure (including
the "identical error for bad user vs bad password" enumeration defense),
refresh token rotation + reuse detection, and the OTP expiry/attempt-limit
lockout behavior.
"""

import pytest

from app.core.exceptions import ConflictError, UnauthorizedError, ValidationFailedError
from app.core.security import verify_password
from app.modules.auth.schemas import LoginRequest, OtpVerifyRequest, RegisterRequest
from app.modules.auth.service import AuthService
from tests.conftest_auth import (
    fake_otp_repository,
    fake_rbac_repository,
    fake_refresh_repository,
    fake_user_repository,
)


def make_service(fake_user_repository, fake_refresh_repository, fake_otp_repository, fake_rbac_repository):
    return AuthService(
        user_repo=fake_user_repository,
        refresh_repo=fake_refresh_repository,
        otp_repo=fake_otp_repository,
        rbac_repo=fake_rbac_repository,
    )


@pytest.mark.asyncio
async def test_register_creates_active_citizen_user(
    fake_user_repository, fake_refresh_repository, fake_otp_repository, fake_rbac_repository
):
    service = make_service(fake_user_repository, fake_refresh_repository, fake_otp_repository, fake_rbac_repository)

    user = await service.register_citizen(
        RegisterRequest(email="citizen@example.com", password="verysecurepw", full_name="Test Citizen")
    )

    assert user.status == "ACTIVE"
    assert user.role.name == "CITIZEN"
    assert verify_password("verysecurepw", user.password_hash)


@pytest.mark.asyncio
async def test_register_duplicate_email_rejected(
    fake_user_repository, fake_refresh_repository, fake_otp_repository, fake_rbac_repository
):
    service = make_service(fake_user_repository, fake_refresh_repository, fake_otp_repository, fake_rbac_repository)
    await service.register_citizen(
        RegisterRequest(email="citizen@example.com", password="verysecurepw", full_name="A")
    )

    with pytest.raises(ConflictError):
        await service.register_citizen(
            RegisterRequest(email="citizen@example.com", password="anotherpassword", full_name="B")
        )


@pytest.mark.asyncio
async def test_login_wrong_password_and_unknown_user_give_same_error(
    fake_user_repository, fake_refresh_repository, fake_otp_repository, fake_rbac_repository
):
    service = make_service(fake_user_repository, fake_refresh_repository, fake_otp_repository, fake_rbac_repository)
    await service.register_citizen(
        RegisterRequest(email="citizen@example.com", password="correct-password", full_name="A")
    )

    with pytest.raises(UnauthorizedError) as wrong_pw_exc:
        await service.login(LoginRequest(identifier="citizen@example.com", password="wrong-password"))

    with pytest.raises(UnauthorizedError) as no_user_exc:
        await service.login(LoginRequest(identifier="nobody@example.com", password="wrong-password"))

    assert str(wrong_pw_exc.value) == str(no_user_exc.value)


@pytest.mark.asyncio
async def test_login_success_issues_token_pair(
    fake_user_repository, fake_refresh_repository, fake_otp_repository, fake_rbac_repository
):
    service = make_service(fake_user_repository, fake_refresh_repository, fake_otp_repository, fake_rbac_repository)
    await service.register_citizen(
        RegisterRequest(email="citizen@example.com", password="correct-password", full_name="A")
    )

    access_token, refresh_token = await service.login(
        LoginRequest(identifier="citizen@example.com", password="correct-password")
    )

    assert access_token and refresh_token
    assert access_token != refresh_token


@pytest.mark.asyncio
async def test_refresh_rotates_and_revokes_old_token(
    fake_user_repository, fake_refresh_repository, fake_otp_repository, fake_rbac_repository
):
    service = make_service(fake_user_repository, fake_refresh_repository, fake_otp_repository, fake_rbac_repository)
    await service.register_citizen(
        RegisterRequest(email="citizen@example.com", password="correct-password", full_name="A")
    )
    _, refresh_token = await service.login(
        LoginRequest(identifier="citizen@example.com", password="correct-password")
    )

    new_access, new_refresh = await service.refresh_access_token(refresh_token)
    assert new_access and new_refresh

    # Reusing the now-rotated-out token must fail (reuse detection).
    with pytest.raises(UnauthorizedError):
        await service.refresh_access_token(refresh_token)


@pytest.mark.asyncio
async def test_otp_verify_wrong_code_increments_attempts_and_eventually_locks(
    fake_user_repository, fake_refresh_repository, fake_otp_repository, fake_rbac_repository
):
    service = make_service(fake_user_repository, fake_refresh_repository, fake_otp_repository, fake_rbac_repository)
    user = await service.register_citizen(
        RegisterRequest(phone="+15551234567", password="correct-password", full_name="A")
    )

    for _ in range(5):
        with pytest.raises(ValidationFailedError):
            await service.verify_otp(
                user_id=user.id,
                data=OtpVerifyRequest(purpose="PHONE_VERIFICATION", otp_code="000000"),
            )

    # 6th attempt is now locked out regardless of correctness.
    with pytest.raises(ValidationFailedError, match="Too many incorrect attempts"):
        await service.verify_otp(
            user_id=user.id,
            data=OtpVerifyRequest(purpose="PHONE_VERIFICATION", otp_code="000000"),
        )

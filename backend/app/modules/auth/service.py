"""
app/modules/auth/service.py

Business logic for registration, login, token lifecycle, and OTP-based
phone verification / password reset.

SCOPE NOTE: this service creates the `users` row and assigns the CITIZEN
role on self-registration. It does NOT create the corresponding `citizens`
profile row (full_name, address, default_ward) — that's owned by whichever
module manages citizen profiles day-to-day, wired in when the Complaint
module (Module 9) is built, since that's the first module that actually
needs to read/write citizen profile fields. Keeping it out of Auth avoids
this module reaching into another bounded context's table.
"""

import hashlib
from datetime import datetime, timedelta, timezone

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError, UnauthorizedError, ValidationFailedError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_otp,
    hash_otp,
    hash_password,
    verify_otp_code,
    verify_password,
    TokenError,
)
from app.modules.auth.repository import OtpRepository, RBACRepository, RefreshTokenRepository, UserRepository
from app.modules.auth.schemas import LoginRequest, OtpVerifyRequest, RegisterRequest

settings = get_settings()

OTP_EXPIRY_MINUTES = 10
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN_SECONDS = 60


def _hash_token_for_storage(raw_token: str) -> str:
    """Refresh tokens are stored hashed (SHA-256 is fine here — the JWT itself
    already carries an expiry and signature; this hash is purely so a leaked
    DB doesn't hand out usable tokens, not a password-strength concern)."""
    return hashlib.sha256(raw_token.encode()).hexdigest()


class AuthService:
    def __init__(
        self,
        user_repo: UserRepository,
        refresh_repo: RefreshTokenRepository,
        otp_repo: OtpRepository,
        rbac_repo: RBACRepository,
    ):
        self.user_repo = user_repo
        self.refresh_repo = refresh_repo
        self.otp_repo = otp_repo
        self.rbac_repo = rbac_repo

    # --- Registration ---

    async def register_citizen(self, data: RegisterRequest):
        if data.email:
            existing = await self.user_repo.get_by_email(data.email)
            if existing:
                raise ConflictError("An account with this email already exists.", field="email")
        if data.phone:
            existing = await self.user_repo.get_by_phone(data.phone)
            if existing:
                raise ConflictError("An account with this phone number already exists.", field="phone")

        citizen_role = await self.user_repo.get_role_by_name("CITIZEN")
        if citizen_role is None:
            # Indicates seed data (Module 3's role INSERTs) wasn't applied — a
            # setup error, not a user error, but still surfaced as a typed error.
            raise ValidationFailedError("CITIZEN role is not configured on this system.")

        user = await self.user_repo.create(
            email=data.email,
            phone=data.phone,
            password_hash=hash_password(data.password),
            role_id=citizen_role.id,
            status="ACTIVE",
            is_phone_verified=False,
        )

        if data.phone:
            await self._issue_otp(user_id=user.id, purpose="PHONE_VERIFICATION")

        return user

    # --- Login / tokens ---

    async def login(self, data: LoginRequest) -> tuple[str, str]:
        user = await self.user_repo.get_by_identifier(data.identifier)
        if user is None or not verify_password(data.password, user.password_hash):
            # Deliberately identical error for "no such user" and "wrong password"
            # — distinguishing them lets an attacker enumerate valid accounts.
            raise UnauthorizedError("Invalid credentials.")

        if user.status != "ACTIVE":
            raise UnauthorizedError("This account is not active. Contact an administrator.")

        access_token = create_access_token(subject=user.id, role=user.role.name)
        refresh_token = create_refresh_token(subject=user.id)

        payload = decode_token(refresh_token, expected_type="refresh")
        expires_at = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)
        await self.refresh_repo.create(
            user_id=user.id, token_hash=_hash_token_for_storage(refresh_token), expires_at=expires_at
        )

        user.last_login_at = datetime.now(timezone.utc)

        return access_token, refresh_token

    async def refresh_access_token(self, raw_refresh_token: str) -> tuple[str, str]:
        try:
            payload = decode_token(raw_refresh_token, expected_type="refresh")
        except TokenError as exc:
            raise UnauthorizedError(str(exc)) from exc

        token_hash = _hash_token_for_storage(raw_refresh_token)
        stored = await self.refresh_repo.get_active_by_hash(token_hash)
        if stored is None:
            # Token is valid JWT-wise but not a live, un-revoked DB record —
            # e.g. already used/rotated, or explicitly logged out.
            raise UnauthorizedError("Refresh token has been revoked or is unknown.")

        user = await self.user_repo.get_by_id(payload["sub"])
        if user is None or user.status != "ACTIVE":
            raise UnauthorizedError("Account is not active.")

        # Rotate: revoke the used refresh token, issue a brand new pair.
        # Rotation means a stolen-and-reused refresh token is detected the
        # next time the legitimate user tries to use their (now-revoked) token.
        await self.refresh_repo.revoke(stored)

        new_access = create_access_token(subject=user.id, role=user.role.name)
        new_refresh = create_refresh_token(subject=user.id)
        new_payload = decode_token(new_refresh, expected_type="refresh")
        new_expires_at = datetime.fromtimestamp(new_payload["exp"], tz=timezone.utc)
        await self.refresh_repo.create(
            user_id=user.id, token_hash=_hash_token_for_storage(new_refresh), expires_at=new_expires_at
        )

        return new_access, new_refresh

    async def logout(self, raw_refresh_token: str) -> None:
        token_hash = _hash_token_for_storage(raw_refresh_token)
        stored = await self.refresh_repo.get_active_by_hash(token_hash)
        if stored is not None:
            await self.refresh_repo.revoke(stored)
        # If it's already invalid/unknown, logout is still a no-op success —
        # the end state (no valid session) is what the caller wanted.

    # --- OTP: phone verification & password reset ---

    async def _issue_otp(self, *, user_id: str, purpose: str) -> str:
        existing = await self.otp_repo.get_latest_active(user_id=user_id, purpose=purpose)
        if existing is not None:
            elapsed = (datetime.now(timezone.utc) - existing.created_at.replace(tzinfo=timezone.utc)).total_seconds()
            if elapsed < OTP_RESEND_COOLDOWN_SECONDS:
                raise ValidationFailedError(
                    f"Please wait before requesting another code.",
                    retry_after_seconds=int(OTP_RESEND_COOLDOWN_SECONDS - elapsed),
                )

        otp_code = generate_otp()
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=OTP_EXPIRY_MINUTES)
        await self.otp_repo.create(
            user_id=user_id, purpose=purpose, otp_code_hash=hash_otp(otp_code), expires_at=expires_at
        )
        # In production this return value is handed to the Notification module
        # (Module 12) to dispatch via SMS — never logged or returned in an API
        # response. Returned here only for the calling router to pass to the
        # notification dispatch call.
        return otp_code

    async def request_otp(self, *, user_id: str, purpose: str) -> None:
        user = await self.user_repo.get_by_id(user_id)
        if user is None:
            raise NotFoundError("User not found.")
        await self._issue_otp(user_id=user_id, purpose=purpose)

    async def verify_otp(self, *, user_id: str, data: OtpVerifyRequest):
        otp = await self.otp_repo.get_latest_active(user_id=user_id, purpose=data.purpose)
        if otp is None:
            raise ValidationFailedError("No pending verification code for this purpose.")

        if otp.attempt_count >= OTP_MAX_ATTEMPTS:
            raise ValidationFailedError("Too many incorrect attempts. Request a new code.")

        if datetime.now(timezone.utc) > otp.expires_at.replace(tzinfo=timezone.utc):
            raise ValidationFailedError("Verification code has expired. Request a new one.")

        if not verify_otp_code(data.otp_code, otp.otp_code_hash):
            await self.otp_repo.increment_attempt(otp)
            raise ValidationFailedError("Incorrect verification code.")

        await self.otp_repo.mark_verified(otp)

        user = await self.user_repo.get_by_id(user_id)
        if user is None:
            raise NotFoundError("User not found.")

        if data.purpose == "PHONE_VERIFICATION":
            user = await self.user_repo.update(user, is_phone_verified=True)
        elif data.purpose == "PASSWORD_RESET":
            if not data.new_password:
                raise ValidationFailedError("new_password is required to complete a password reset.")
            user = await self.user_repo.update(user, password_hash=hash_password(data.new_password))
            # Password reset invalidates all existing sessions — a leaked
            # password shouldn't leave old refresh tokens usable.
            await self.refresh_repo.revoke_all_for_user(user_id)

        return user

    # --- RBAC support (used by dependencies.py's require_permission) ---

    async def get_permission_codes(self, role_id: int) -> set[str]:
        return await self.rbac_repo.get_permission_codes_for_role(role_id)

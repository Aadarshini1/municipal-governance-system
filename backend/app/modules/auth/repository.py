"""
app/modules/auth/repository.py

Data access for users, refresh tokens, OTPs, and role/permission lookups.
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.base_repository import BaseRepository
from app.modules.auth.models import OtpVerification, Permission, RefreshToken, Role, RolePermission, User


class UserRepository(BaseRepository[User]):
    model = User

    async def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email, User.deleted_at.is_(None))
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_phone(self, phone: str) -> User | None:
        stmt = select(User).where(User.phone == phone, User.deleted_at.is_(None))
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_identifier(self, identifier: str) -> User | None:
        """identifier may be an email or a phone number — login accepts either."""
        if "@" in identifier:
            return await self.get_by_email(identifier)
        return await self.get_by_phone(identifier)

    async def get_role_by_name(self, name: str) -> Role | None:
        stmt = select(Role).where(Role.name == name, Role.deleted_at.is_(None))
        return (await self.session.execute(stmt)).scalar_one_or_none()


class RefreshTokenRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, user_id: str, token_hash: str, expires_at: datetime) -> RefreshToken:
        row = RefreshToken(user_id=user_id, token_hash=token_hash, expires_at=expires_at)
        self.session.add(row)
        await self.session.flush()
        return row

    async def get_active_by_hash(self, token_hash: str) -> RefreshToken | None:
        # expires_at is checked here too, in addition to the JWT's own `exp`
        # claim being validated at decode time — defense in depth, so a DB
        # record surviving past its logical expiry (e.g. clock skew, a bug
        # in token creation) can't be used even if the JWT signature check
        # somehow passed.
        stmt = select(RefreshToken).where(
            RefreshToken.token_hash == token_hash,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > datetime.now(timezone.utc),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def revoke(self, token: RefreshToken) -> None:
        token.revoked_at = datetime.now(timezone.utc)
        await self.session.flush()

    async def revoke_all_for_user(self, user_id: str) -> None:
        stmt = select(RefreshToken).where(
            RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)
        )
        rows = (await self.session.execute(stmt)).scalars().all()
        for row in rows:
            row.revoked_at = datetime.now(timezone.utc)
        await self.session.flush()


class OtpRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(
        self, *, user_id: str, purpose: str, otp_code_hash: str, expires_at: datetime
    ) -> OtpVerification:
        row = OtpVerification(
            user_id=user_id, purpose=purpose, otp_code_hash=otp_code_hash, expires_at=expires_at
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def get_latest_active(self, *, user_id: str, purpose: str) -> OtpVerification | None:
        stmt = (
            select(OtpVerification)
            .where(
                OtpVerification.user_id == user_id,
                OtpVerification.purpose == purpose,
                OtpVerification.verified_at.is_(None),
            )
            .order_by(OtpVerification.created_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def increment_attempt(self, otp: OtpVerification) -> None:
        otp.attempt_count += 1
        await self.session.flush()

    async def mark_verified(self, otp: OtpVerification) -> None:
        otp.verified_at = datetime.now(timezone.utc)
        await self.session.flush()


class RBACRepository:
    """Permission-code lookups for RBAC enforcement finer than role alone."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_permission_codes_for_role(self, role_id: int) -> set[str]:
        stmt = (
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role_id, Permission.deleted_at.is_(None))
        )
        result = await self.session.execute(stmt)
        return {row[0] for row in result.all()}

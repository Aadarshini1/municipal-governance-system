"""
app/core/dependencies.py

Cross-cutting FastAPI dependencies used by every module's router.

Module 8 update: get_current_user now does a real DB-backed lookup
(user must exist, be active, not soft-deleted) instead of the Module 7
structural stub that only decoded the JWT. require_permission adds
fine-grained, permission-code-level checks on top of require_role's
coarser role check — routes can use whichever fits (require_role for
"only these role names", require_permission for "must hold this specific
capability, regardless of role name").
"""

from dataclasses import dataclass

from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import PermissionDeniedError, UnauthorizedError
from app.core.security import TokenError, decode_token


@dataclass
class CurrentUser:
    id: str
    role: str
    role_id: int


async def get_current_user(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_db),
) -> CurrentUser:
    if not authorization or not authorization.startswith("Bearer "):
        raise UnauthorizedError("Missing or malformed Authorization header.")

    token = authorization.removeprefix("Bearer ").strip()
    try:
        payload = decode_token(token, expected_type="access")
    except TokenError as exc:
        raise UnauthorizedError(str(exc)) from exc

    # Real DB-backed check: the JWT being validly signed isn't enough — the
    # user must still exist and be active. This is what makes account
    # suspension/deletion take effect immediately rather than waiting up to
    # access_token_expire_minutes for a stale token to naturally expire.
    from app.modules.auth.repository import UserRepository  # local import avoids a circular import

    user_repo = UserRepository(session)
    user = await user_repo.get_by_id(payload["sub"])
    if user is None:
        raise UnauthorizedError("User no longer exists.")
    if user.status != "ACTIVE":
        raise UnauthorizedError("Account is not active.")

    return CurrentUser(id=user.id, role=user.role.name, role_id=user.role_id)


def require_role(*allowed_roles: str):
    """Dependency factory: require_role("ADMIN", "COMMISSIONER") guards a
    route to only those role names. Coarse-grained — use require_permission
    when a capability doesn't map cleanly to "any of these roles"."""

    async def _check(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in allowed_roles:
            raise PermissionDeniedError(
                f"Role '{user.role}' is not permitted to access this resource.",
                required_roles=list(allowed_roles),
            )
        return user

    return _check


def require_permission(permission_code: str):
    """Dependency factory checking a specific permission code (e.g.
    'complaint.reassign', 'ward.boundary.upload') granted to the user's role
    via role_permissions — finer-grained than require_role, and the
    preferred check whenever a capability might be granted to more than
    one role or reassigned between roles without a code change."""

    async def _check(
        user: CurrentUser = Depends(get_current_user),
        session: AsyncSession = Depends(get_db),
    ) -> CurrentUser:
        from app.modules.auth.repository import RBACRepository

        rbac_repo = RBACRepository(session)
        codes = await rbac_repo.get_permission_codes_for_role(user.role_id)
        if permission_code not in codes:
            raise PermissionDeniedError(
                f"Missing required permission '{permission_code}'.",
                required_permission=permission_code,
            )
        return user

    return _check


async def get_db_session(session: AsyncSession = Depends(get_db)) -> AsyncSession:
    return session

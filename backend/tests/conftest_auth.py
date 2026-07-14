"""
tests/conftest_auth.py

Fake in-memory repositories for AuthService unit tests, following the same
pattern as tests/conftest.py's FakeDepartmentRepository. Kept in a
separate file (imported explicitly by test_auth_service.py) rather than
added to the shared conftest.py, since these fakes are specific to auth's
richer repository interfaces (UserRepository, RefreshTokenRepository,
OtpRepository, RBACRepository) and would clutter the shared fixture file.
"""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest


class FakeRole:
    def __init__(self, id_: int, name: str):
        self.id = id_
        self.name = name


class FakeUserRepository:
    def __init__(self):
        self._rows: dict[str, object] = {}
        self._next_id = 1
        self.roles = {"CITIZEN": FakeRole(1, "CITIZEN"), "ADMIN": FakeRole(5, "ADMIN")}

    async def get_role_by_name(self, name: str):
        return self.roles.get(name)

    async def get_by_email(self, email: str):
        return next((u for u in self._rows.values() if u.email == email and u.deleted_at is None), None)

    async def get_by_phone(self, phone: str):
        return next((u for u in self._rows.values() if u.phone == phone and u.deleted_at is None), None)

    async def get_by_identifier(self, identifier: str):
        if "@" in identifier:
            return await self.get_by_email(identifier)
        return await self.get_by_phone(identifier)

    async def get_by_id(self, id_: str, include_deleted: bool = False):
        return self._rows.get(id_)

    async def create(self, **fields):
        user_id = f"user-{self._next_id}"
        self._next_id += 1
        role = next(r for r in self.roles.values() if r.id == fields["role_id"])
        user = SimpleNamespace(
            id=user_id,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
            deleted_at=None,
            role=role,
            **fields,
        )
        self._rows[user_id] = user
        return user

    async def update(self, instance, **fields):
        for key, value in fields.items():
            setattr(instance, key, value)
        return instance


class FakeRefreshTokenRepository:
    def __init__(self):
        self._rows: dict[str, object] = {}

    async def create(self, user_id, token_hash, expires_at):
        row = SimpleNamespace(user_id=user_id, token_hash=token_hash, expires_at=expires_at, revoked_at=None)
        self._rows[token_hash] = row
        return row

    async def get_active_by_hash(self, token_hash):
        row = self._rows.get(token_hash)
        if row is None or row.revoked_at is not None:
            return None
        return row

    async def revoke(self, token):
        token.revoked_at = datetime.now(timezone.utc)

    async def revoke_all_for_user(self, user_id):
        for row in self._rows.values():
            if row.user_id == user_id:
                row.revoked_at = datetime.now(timezone.utc)


class FakeOtpRepository:
    def __init__(self):
        self._rows: list = []

    async def create(self, *, user_id, purpose, otp_code_hash, expires_at):
        row = SimpleNamespace(
            user_id=user_id,
            purpose=purpose,
            otp_code_hash=otp_code_hash,
            expires_at=expires_at,
            verified_at=None,
            attempt_count=0,
            created_at=datetime.now(timezone.utc),
        )
        self._rows.append(row)
        return row

    async def get_latest_active(self, *, user_id, purpose):
        candidates = [
            r for r in self._rows if r.user_id == user_id and r.purpose == purpose and r.verified_at is None
        ]
        if not candidates:
            return None
        return sorted(candidates, key=lambda r: r.created_at)[-1]

    async def increment_attempt(self, otp):
        otp.attempt_count += 1

    async def mark_verified(self, otp):
        otp.verified_at = datetime.now(timezone.utc)


class FakeRBACRepository:
    async def get_permission_codes_for_role(self, role_id: int) -> set[str]:
        return {"complaint.create"} if role_id == 1 else set()


@pytest.fixture
def fake_user_repository():
    return FakeUserRepository()


@pytest.fixture
def fake_refresh_repository():
    return FakeRefreshTokenRepository()


@pytest.fixture
def fake_otp_repository():
    return FakeOtpRepository()


@pytest.fixture
def fake_rbac_repository():
    return FakeRBACRepository()

"""
tests/conftest.py

Shared pytest fixtures. Unit tests (service-layer logic) use a fake
repository — no DB at all — for speed and isolation (see test_departments.py).
Integration tests (not shown in this module) would instead spin up a real
Postgres test container; that's introduced alongside the Testing module
later in the build (Module 16), not needed for Module 7's scaffold tests.
"""

import pytest


class FakeDepartmentRepository:
    """In-memory stand-in for DepartmentRepository, used to unit-test
    DepartmentService's business rules without touching a real database."""

    def __init__(self):
        self._rows: dict[int, object] = {}
        self._next_id = 1

    async def get_by_name(self, name: str):
        return next((r for r in self._rows.values() if r.name == name and r.deleted_at is None), None)

    async def get_by_id(self, id_: int, include_deleted: bool = False):
        row = self._rows.get(id_)
        if row is None:
            return None
        if not include_deleted and row.deleted_at is not None:
            return None
        return row

    async def list(self, *, offset: int = 0, limit: int = 50, include_deleted: bool = False):
        rows = [r for r in self._rows.values() if include_deleted or r.deleted_at is None]
        return rows[offset : offset + limit], len(rows)

    async def create(self, **fields):
        from types import SimpleNamespace
        from datetime import datetime, timezone

        row = SimpleNamespace(
            id=self._next_id,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
            deleted_at=None,
            **fields,
        )
        self._rows[row.id] = row
        self._next_id += 1
        return row

    async def update(self, instance, **fields):
        for key, value in fields.items():
            setattr(instance, key, value)
        return instance

    async def soft_delete(self, instance):
        from datetime import datetime, timezone

        instance.deleted_at = datetime.now(timezone.utc)
        return instance


@pytest.fixture
def fake_department_repository():
    return FakeDepartmentRepository()

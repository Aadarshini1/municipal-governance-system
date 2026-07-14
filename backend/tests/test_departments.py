"""
tests/test_departments.py

Unit tests for the service layer only — routers and repositories are
thin/declarative enough not to need their own unit tests (they're covered
by integration tests in Module 16). This file demonstrates the pattern
every module's service tests follow: exercise DepartmentService against
the fake repository fixture, assert on business rules and raised exceptions.
"""

import pytest

from app.core.exceptions import ConflictError, NotFoundError
from app.modules.departments.schemas import DepartmentCreate, DepartmentUpdate
from app.modules.departments.service import DepartmentService


@pytest.mark.asyncio
async def test_create_department_success(fake_department_repository):
    service = DepartmentService(fake_department_repository)

    result = await service.create_department(DepartmentCreate(name="Sanitation", description="Waste mgmt"))

    assert result.id == 1
    assert result.name == "Sanitation"


@pytest.mark.asyncio
async def test_create_department_duplicate_name_rejected(fake_department_repository):
    service = DepartmentService(fake_department_repository)
    await service.create_department(DepartmentCreate(name="Sanitation"))

    with pytest.raises(ConflictError):
        await service.create_department(DepartmentCreate(name="Sanitation"))


@pytest.mark.asyncio
async def test_get_department_not_found_raises(fake_department_repository):
    service = DepartmentService(fake_department_repository)

    with pytest.raises(NotFoundError):
        await service.get_department(999)


@pytest.mark.asyncio
async def test_update_department_to_existing_name_rejected(fake_department_repository):
    service = DepartmentService(fake_department_repository)
    await service.create_department(DepartmentCreate(name="Sanitation"))
    roads = await service.create_department(DepartmentCreate(name="Roads"))

    with pytest.raises(ConflictError):
        await service.update_department(roads.id, DepartmentUpdate(name="Sanitation"))


@pytest.mark.asyncio
async def test_soft_delete_excludes_from_list(fake_department_repository):
    service = DepartmentService(fake_department_repository)
    dept = await service.create_department(DepartmentCreate(name="Sanitation"))

    await service.delete_department(dept.id)
    items, total = await service.list_departments(offset=0, limit=10)

    assert total == 0
    assert items == []

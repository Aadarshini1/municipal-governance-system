"""
app/modules/departments/router.py

HTTP transport layer only — parses request, calls the service, serializes
the response. No business logic lives here (see service.py). This is the
template every other module's router.py follows.
"""

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_role
from app.common.pagination import PagedResponse, PageParams
from app.modules.departments.repository import DepartmentRepository
from app.modules.departments.schemas import DepartmentCreate, DepartmentRead, DepartmentUpdate
from app.modules.departments.service import DepartmentService

router = APIRouter(prefix="/departments", tags=["Departments"])


def get_department_service(session: AsyncSession = Depends(get_db)) -> DepartmentService:
    """Per-request service instantiation — wires the request-scoped DB
    session into a fresh repository/service pair. This is the DI pattern
    every module's router repeats."""
    return DepartmentService(DepartmentRepository(session))


@router.post(
    "",
    response_model=DepartmentRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role("ADMIN"))],
)
async def create_department(
    payload: DepartmentCreate,
    service: DepartmentService = Depends(get_department_service),
):
    return await service.create_department(payload)


@router.get("/{department_id}", response_model=DepartmentRead)
async def get_department(
    department_id: int,
    service: DepartmentService = Depends(get_department_service),
):
    return await service.get_department(department_id)


@router.get("", response_model=PagedResponse[DepartmentRead])
async def list_departments(
    params: PageParams = Depends(),
    service: DepartmentService = Depends(get_department_service),
):
    items, total = await service.list_departments(offset=params.offset, limit=params.page_size)
    return PagedResponse.build(items, total, params)


@router.patch(
    "/{department_id}",
    response_model=DepartmentRead,
    dependencies=[Depends(require_role("ADMIN"))],
)
async def update_department(
    department_id: int,
    payload: DepartmentUpdate,
    service: DepartmentService = Depends(get_department_service),
):
    return await service.update_department(department_id, payload)


@router.delete(
    "/{department_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_role("ADMIN"))],
)
async def delete_department(
    department_id: int,
    service: DepartmentService = Depends(get_department_service),
):
    await service.delete_department(department_id)

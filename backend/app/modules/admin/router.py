"""
app/modules/admin/router.py (+ inline schemas/repository/service below,
combined into one file for this module since each entity's CRUD is thin —
split into separate files the same way departments/auth were if any one
of these grows real business logic beyond CRUD + uniqueness checks).
"""

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, UploadFile, File, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.base_repository import BaseRepository
from app.modules.admin.models import Councillor
from app.common.base_schema import TimestampedSchema
from app.common.pagination import PagedResponse, PageParams
from app.core.database import get_db
from app.core.dependencies import CurrentUser, require_permission
from app.core.exceptions import ConflictError, NotFoundError
from app.modules.admin.models import ComplaintCategory, Ward
from app.modules.auth.repository import UserRepository
from app.modules.auth.schemas import UserRead

router = APIRouter(prefix="/admin", tags=["Admin"])


class CouncillorRepository(BaseRepository[Councillor]):
    model = Councillor

    async def get_by_ward_id(self, ward_id: int) -> Councillor | None:
        stmt = select(Councillor).where(Councillor.ward_id == ward_id, Councillor.deleted_at.is_(None))
        return (await self.session.execute(stmt)).scalar_one_or_none()


# --- Wards ---

class WardCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    code: str = Field(..., min_length=1, max_length=20)
    municipality: str = Field(..., min_length=2, max_length=100)


class WardRead(TimestampedSchema):
    id: int
    name: str
    code: str
    municipality: str
    councillor_id: str | None


class WardRepository(BaseRepository[Ward]):
    model = Ward

    async def get_by_code(self, code: str, municipality: str) -> Ward | None:
        stmt = select(Ward).where(Ward.code == code, Ward.municipality == municipality, Ward.deleted_at.is_(None))
        return (await self.session.execute(stmt)).scalar_one_or_none()


def get_ward_repository(session: AsyncSession = Depends(get_db)) -> WardRepository:
    return WardRepository(session)


@router.post("/wards", response_model=WardRead, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_permission("ward.manage"))])
async def create_ward(payload: WardCreate, repo: WardRepository = Depends(get_ward_repository)):
    existing = await repo.get_by_code(payload.code, payload.municipality)
    if existing:
        raise ConflictError(f"Ward code '{payload.code}' already exists in {payload.municipality}.")
    return await repo.create(**payload.model_dump())


@router.get("/wards", response_model=PagedResponse[WardRead])
async def list_wards(params: PageParams = Depends(), repo: WardRepository = Depends(get_ward_repository)):
    items, total = await repo.list(offset=params.offset, limit=params.page_size)
    return PagedResponse.build(items, total, params)


@router.post("/wards/{ward_id}/boundary", status_code=status.HTTP_201_CREATED)
async def upload_ward_boundary(
    ward_id: int,
    file: UploadFile = File(...),
    current_user: CurrentUser = Depends(require_permission("ward.boundary.upload")),
    repo: WardRepository = Depends(get_ward_repository),
):
    """Delegates to Module 5's boundary_importer.import_ward_boundary —
    strict validation, overlap flagging, soft-deleted history, all as
    designed in that module. This endpoint is the transport wiring only."""
    import tempfile
    from pathlib import Path

    from gis_module.boundary_importer import import_ward_boundary

    ward = await repo.get_by_id(ward_id)
    if ward is None:
        raise NotFoundError(f"Ward {ward_id} not found.")

    suffix = Path(file.filename or "boundary.geojson").suffix or ".geojson"
    contents = await file.read()
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(contents)
        tmp_path = Path(tmp.name)

    try:
        # boundary_importer works against a sync Connection (Module 5's
        # design) — same known sync/async boundary noted in
        # app/core/database.get_sync_engine's docstring.
        from app.core.database import get_sync_engine

        engine = get_sync_engine()
        with engine.begin() as conn:
            result = import_ward_boundary(
                conn, ward_id=ward_id, file_path=tmp_path, imported_by_user_id=current_user.id
            )
    finally:
        tmp_path.unlink(missing_ok=True)

    return {
        "ward_id": result.ward_id,
        "boundary_id": result.boundary_id,
        "overlap_warning": result.had_overlap_warning,
        "overlapping_ward_ids": result.overlapping_ward_ids,
    }


# --- Complaint Categories ---

class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    description: str | None = None
    department_id: int
    icon_key: str | None = None


class CategoryRead(TimestampedSchema):
    id: int
    name: str
    description: str | None
    department_id: int


class CategoryRepository(BaseRepository[ComplaintCategory]):
    model = ComplaintCategory

    async def get_by_name(self, name: str) -> ComplaintCategory | None:
        stmt = select(ComplaintCategory).where(
            ComplaintCategory.name == name, ComplaintCategory.deleted_at.is_(None)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()


def get_category_repository(session: AsyncSession = Depends(get_db)) -> CategoryRepository:
    return CategoryRepository(session)


@router.post("/categories", response_model=CategoryRead, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_permission("category.manage"))])
async def create_category(payload: CategoryCreate, repo: CategoryRepository = Depends(get_category_repository)):
    existing = await repo.get_by_name(payload.name)
    if existing:
        raise ConflictError(f"Category '{payload.name}' already exists.")
    return await repo.create(**payload.model_dump())


@router.get("/categories", response_model=PagedResponse[CategoryRead])
async def list_categories(params: PageParams = Depends(), repo: CategoryRepository = Depends(get_category_repository)):
    items, total = await repo.list(offset=params.offset, limit=params.page_size)
    return PagedResponse.build(items, total, params)


# --- User management ---

class UserStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(ACTIVE|INACTIVE|SUSPENDED)$")


@router.get("/users", response_model=PagedResponse[UserRead])
async def list_users(
    params: PageParams = Depends(),
    _: CurrentUser = Depends(require_permission("user.manage")),
    session: AsyncSession = Depends(get_db),
):
    repo = UserRepository(session)
    items, total = await repo.list(offset=params.offset, limit=params.page_size)
    return PagedResponse.build(items, total, params)


@router.patch("/users/{user_id}/status", response_model=UserRead,
              dependencies=[Depends(require_permission("user.manage"))])
async def update_user_status(
    user_id: str, payload: UserStatusUpdate, session: AsyncSession = Depends(get_db)
):
    repo = UserRepository(session)
    user = await repo.get_by_id(user_id)
    if user is None:
        raise NotFoundError(f"User {user_id} not found.")
    return await repo.update(user, status=payload.status)

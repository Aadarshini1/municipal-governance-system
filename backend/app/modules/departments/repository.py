"""
app/modules/departments/repository.py

Data-access layer for departments. Inherits all generic CRUD from
BaseRepository; only module-specific queries (name lookup, uniqueness
check) live here.
"""

from sqlalchemy import select

from app.common.base_repository import BaseRepository
from app.modules.departments.models import Department


class DepartmentRepository(BaseRepository[Department]):
    model = Department

    async def get_by_name(self, name: str) -> Department | None:
        stmt = select(Department).where(
            Department.name == name, Department.deleted_at.is_(None)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

"""app/modules/assignments/repository.py"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.base_repository import BaseRepository
from app.modules.assignments.models import Assignment, Worker


class WorkerRepository(BaseRepository[Worker]):
    model = Worker

    async def get_by_user_id(self, user_id: str) -> Worker | None:
        stmt = select(Worker).where(Worker.user_id == user_id, Worker.deleted_at.is_(None))
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_available_in_department(self, department_id: int) -> list[Worker]:
        stmt = select(Worker).where(
            Worker.department_id == department_id,
            Worker.availability_status == "AVAILABLE",
            Worker.deleted_at.is_(None),
        )
        return list((await self.session.execute(stmt)).scalars().all())


class AssignmentRepository(BaseRepository[Assignment]):
    model = Assignment

    async def get_active_for_complaint(self, complaint_id: str) -> Assignment | None:
        stmt = select(Assignment).where(Assignment.complaint_id == complaint_id, Assignment.status == "ACTIVE")
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_active_for_worker(self, worker_id: str, offset: int, limit: int):
        from sqlalchemy import func as sa_func

        stmt = select(Assignment).where(Assignment.worker_id == worker_id, Assignment.status == "ACTIVE")
        count_stmt = select(sa_func.count()).select_from(Assignment).where(
            Assignment.worker_id == worker_id, Assignment.status == "ACTIVE"
        )
        total = (await self.session.execute(count_stmt)).scalar_one()
        result = await self.session.execute(stmt.offset(offset).limit(limit))
        return list(result.scalars().all()), total

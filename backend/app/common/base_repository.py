"""
app/common/base_repository.py

Generic repository base class. Every domain module's repository subclasses
this instead of re-implementing the same CRUD + soft-delete + pagination
boilerplate. Domain-specific query methods (e.g. "find complaints by ward")
live in the subclass, not here.

Repository Pattern rationale: services never construct SQLAlchemy queries
directly — they call repository methods. This keeps the ORM/SQL layer
swappable and keeps services testable with a fake/in-memory repository.
"""

from typing import Generic, TypeVar
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base

ModelType = TypeVar("ModelType", bound=Base)


class BaseRepository(Generic[ModelType]):
    model: type[ModelType]

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_id(self, id_: UUID | int, include_deleted: bool = False) -> ModelType | None:
        stmt = select(self.model).where(self.model.id == id_)
        if not include_deleted:
            stmt = stmt.where(self.model.deleted_at.is_(None))
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list(
        self,
        *,
        offset: int = 0,
        limit: int = 50,
        include_deleted: bool = False,
    ) -> tuple[list[ModelType], int]:
        base_stmt = select(self.model)
        count_stmt = select(func.count()).select_from(self.model)

        if not include_deleted:
            base_stmt = base_stmt.where(self.model.deleted_at.is_(None))
            count_stmt = count_stmt.where(self.model.deleted_at.is_(None))

        total = (await self.session.execute(count_stmt)).scalar_one()
        result = await self.session.execute(base_stmt.offset(offset).limit(limit))
        return list(result.scalars().all()), total

    async def create(self, **fields) -> ModelType:
        instance = self.model(**fields)
        self.session.add(instance)
        await self.session.flush()  # populate generated PK/defaults without ending the transaction
        return instance

    async def update(self, instance: ModelType, **fields) -> ModelType:
        for key, value in fields.items():
            setattr(instance, key, value)
        await self.session.flush()
        return instance

    async def soft_delete(self, instance: ModelType) -> ModelType:
        from datetime import datetime, timezone
        instance.deleted_at = datetime.now(timezone.utc)
        await self.session.flush()
        return instance

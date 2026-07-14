"""
app/modules/citizens/models.py + repository.py + service.py (combined for
brevity — this module is small: one table, get-or-create semantics only).

Fulfils the deferral noted at the end of Module 8: citizen profile rows
(full_name, address, default_ward) are created here, lazily, the first
time a CITIZEN user does something that needs a profile (filing a
complaint). This avoids a separate "complete your profile" onboarding
step blocking complaint submission — the profile is built from data the
citizen is providing anyway (name comes from registration in a fuller
build; here we accept it inline on first complaint submission if missing).
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.common.base_repository import BaseRepository
from app.core.database import Base


class Citizen(Base):
    __tablename__ = "citizens"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, server_default=func.uuid_generate_v4())
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_ward_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("wards.id", ondelete="SET NULL"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CitizenRepository(BaseRepository[Citizen]):
    model = Citizen

    async def get_by_user_id(self, user_id: str) -> Citizen | None:
        stmt = select(Citizen).where(Citizen.user_id == user_id, Citizen.deleted_at.is_(None))
        return (await self.session.execute(stmt)).scalar_one_or_none()


class CitizenService:
    def __init__(self, repository: CitizenRepository):
        self.repository = repository

    async def get_or_create_profile(self, *, user_id: str, full_name: str) -> Citizen:
        existing = await self.repository.get_by_user_id(user_id)
        if existing is not None:
            return existing
        return await self.repository.create(user_id=user_id, full_name=full_name)

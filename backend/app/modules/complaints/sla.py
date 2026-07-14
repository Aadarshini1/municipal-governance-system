"""
app/modules/complaints/sla.py

SLAConfiguration ORM + repository, and the pure function that computes
sla_due_at at complaint-creation time. Kept in the complaints module
(rather than a separate "sla" module) since it has exactly one consumer
right now — split out later if Admin's SLA-management UI (Module 10)
needs its own dedicated CRUD surface beyond read-only lookup.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import ForeignKey, Integer, String, select
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base


class SLAConfiguration(Base):
    __tablename__ = "sla_configurations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("complaint_categories.id"), nullable=False)
    priority: Mapped[str] = mapped_column(String(10), nullable=False)
    sla_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    escalation_hours: Mapped[int] = mapped_column(Integer, nullable=False)


class SLARepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get(self, *, category_id: int | None, priority: str) -> SLAConfiguration | None:
        if category_id is None:
            return None
        stmt = select(SLAConfiguration).where(
            SLAConfiguration.category_id == category_id, SLAConfiguration.priority == priority
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()


# Fallback used when no SLA row is configured yet for a (category, priority)
# pair — the complaint still gets a due date so the escalation sweep has
# something to check, rather than silently never escalating.
DEFAULT_SLA_HOURS_BY_PRIORITY = {"LOW": 168, "MEDIUM": 72, "HIGH": 48, "CRITICAL": 24}


def compute_sla_due_at(*, sla_config: SLAConfiguration | None, priority: str, from_time: datetime | None = None) -> datetime:
    base = from_time or datetime.now(timezone.utc)
    hours = sla_config.sla_hours if sla_config else DEFAULT_SLA_HOURS_BY_PRIORITY.get(priority, 72)
    return base + timedelta(hours=hours)

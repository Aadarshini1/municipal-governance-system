"""app/modules/complaints/repository.py"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.base_repository import BaseRepository
from app.modules.complaints.models import Complaint, ComplaintImage, ComplaintStatusHistory


class ComplaintRepository(BaseRepository[Complaint]):
    model = Complaint

    async def list_by_citizen(self, citizen_id: str, offset: int, limit: int):
        stmt = (
            select(Complaint)
            .where(Complaint.citizen_id == citizen_id, Complaint.deleted_at.is_(None))
            .order_by(Complaint.created_at.desc())
        )
        count_stmt = select(func.count()).select_from(Complaint).where(
            Complaint.citizen_id == citizen_id, Complaint.deleted_at.is_(None)
        )
        total = (await self.session.execute(count_stmt)).scalar_one()
        result = await self.session.execute(stmt.offset(offset).limit(limit))
        return list(result.scalars().all()), total

    async def list_by_ward(self, ward_id: int, status: str | None, offset: int, limit: int):
        conditions = [Complaint.ward_id == ward_id, Complaint.deleted_at.is_(None)]
        if status:
            conditions.append(Complaint.status == status)
        stmt = select(Complaint).where(and_(*conditions)).order_by(Complaint.sla_due_at.asc().nulls_last())
        count_stmt = select(func.count()).select_from(Complaint).where(and_(*conditions))
        total = (await self.session.execute(count_stmt)).scalar_one()
        result = await self.session.execute(stmt.offset(offset).limit(limit))
        return list(result.scalars().all()), total

    async def find_nearby_same_category(
        self, *, latitude: float, longitude: float, category_id: int | None, within_hours: int = 72
    ) -> list[Complaint]:
        """Coarse duplicate-detection candidate search: same category, filed
        within the last N hours, within a rough bounding box (~150m at
        mid-latitudes). This feeds AI duplicate confirmation (Module 13) —
        it's a candidate filter, not the final duplicate decision."""
        if category_id is None:
            return []
        delta = 0.0015  # ~150m
        since = datetime.now(timezone.utc) - timedelta(hours=within_hours)
        stmt = select(Complaint).where(
            Complaint.category_id == category_id,
            Complaint.deleted_at.is_(None),
            Complaint.created_at >= since,
            Complaint.latitude.between(latitude - delta, latitude + delta),
            Complaint.longitude.between(longitude - delta, longitude + delta),
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def find_sla_breached(self, limit: int = 200) -> list[Complaint]:
        """Used by the escalation sweep (Module 10/12): complaints past
        sla_due_at that haven't reached a terminal state."""
        terminal = ("RESOLVED", "CLOSED", "ESCALATED", "REJECTED")
        stmt = (
            select(Complaint)
            .where(
                Complaint.deleted_at.is_(None),
                Complaint.sla_due_at.is_not(None),
                Complaint.sla_due_at < datetime.now(timezone.utc),
                Complaint.status.not_in(terminal),
            )
            .limit(limit)
        )
        return list((await self.session.execute(stmt)).scalars().all())


class ComplaintImageRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, *, complaint_id: str, image_url: str, image_type: str, uploaded_by: str):
        row = ComplaintImage(
            complaint_id=complaint_id, image_url=image_url, image_type=image_type, uploaded_by=uploaded_by
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def list_for_complaint(self, complaint_id: str) -> list[ComplaintImage]:
        stmt = select(ComplaintImage).where(
            ComplaintImage.complaint_id == complaint_id, ComplaintImage.deleted_at.is_(None)
        )
        return list((await self.session.execute(stmt)).scalars().all())


class ComplaintStatusHistoryRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def append(self, *, complaint_id: str, old_status: str | None, new_status: str, changed_by: str | None, remarks: str | None = None):
        row = ComplaintStatusHistory(
            complaint_id=complaint_id, old_status=old_status, new_status=new_status,
            changed_by=changed_by, remarks=remarks,
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def list_for_complaint(self, complaint_id: str) -> list[ComplaintStatusHistory]:
        stmt = (
            select(ComplaintStatusHistory)
            .where(ComplaintStatusHistory.complaint_id == complaint_id)
            .order_by(ComplaintStatusHistory.created_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

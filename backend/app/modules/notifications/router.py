"""app/modules/notifications/repository.py + service.py + router.py combined."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.base_repository import BaseRepository
from app.common.pagination import PagedResponse, PageParams
from app.core.database import get_db
from app.core.dependencies import CurrentUser, get_current_user
from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.modules.notifications.models import Notification
from app.modules.notifications.providers import get_provider_for_channel

router = APIRouter(prefix="/notifications", tags=["Notifications"])


class NotificationRepository(BaseRepository[Notification]):
    model = Notification

    async def list_for_user(self, user_id: str, offset: int, limit: int):
        from sqlalchemy import func as sa_func

        stmt = select(Notification).where(Notification.user_id == user_id).order_by(Notification.created_at.desc())
        count_stmt = select(sa_func.count()).select_from(Notification).where(Notification.user_id == user_id)
        total = (await self.session.execute(count_stmt)).scalar_one()
        result = await self.session.execute(stmt.offset(offset).limit(limit))
        return list(result.scalars().all()), total


class NotificationService:
    """
    Called from other modules' services (complaint submission, assignment,
    escalation) as a fire-and-forget dispatch — never awaited in a way that
    would block/fail the caller's own transaction. In production this would
    enqueue onto Celery (see notifications/tasks.py) rather than dispatch
    inline; inline dispatch is used here for simplicity in the reference
    implementation, with the queue-based path noted as the production path.
    """

    def __init__(self, repository: NotificationRepository):
        self.repository = repository

    async def notify(
        self, *, user_id: str, title: str, message: str, channel: str = "IN_APP",
        related_complaint_id: str | None = None, recipient_address: str | None = None,
    ) -> Notification:
        record = await self.repository.create(
            user_id=user_id, title=title, message=message, channel=channel,
            status="QUEUED", related_complaint_id=related_complaint_id,
        )
        provider = get_provider_for_channel(channel)
        sent = await provider.send(recipient=recipient_address or user_id, title=title, message=message)
        record = await self.repository.update(record, status="SENT" if sent else "FAILED")
        return record

    async def list_for_user(self, user_id: str, offset: int, limit: int):
        return await self.repository.list_for_user(user_id, offset, limit)

    async def mark_read(self, notification_id: str, user_id: str) -> Notification:
        notification = await self.repository.get_by_id(notification_id)
        if notification is None:
            raise NotFoundError("Notification not found.")
        if notification.user_id != user_id:
            raise PermissionDeniedError("This notification does not belong to you.")
        return await self.repository.update(notification, read_at=datetime.now(timezone.utc), status="READ")


class NotificationRead(BaseModel):
    id: str
    title: str
    message: str
    channel: str
    status: str
    read_at: datetime | None
    created_at: datetime

    class Config:
        from_attributes = True


def get_notification_service(session: AsyncSession = Depends(get_db)) -> NotificationService:
    return NotificationService(NotificationRepository(session))


@router.get("", response_model=PagedResponse[NotificationRead])
async def list_my_notifications(
    params: PageParams = Depends(),
    current_user: CurrentUser = Depends(get_current_user),
    service: NotificationService = Depends(get_notification_service),
):
    items, total = await service.list_for_user(current_user.id, params.offset, params.page_size)
    return PagedResponse.build(items, total, params)


@router.patch("/{notification_id}/read", response_model=NotificationRead)
async def mark_notification_read(
    notification_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    service: NotificationService = Depends(get_notification_service),
):
    return await service.mark_read(notification_id, current_user.id)

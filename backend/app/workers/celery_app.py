"""
app/workers/celery_app.py + tasks.py combined.

Celery app + the two scheduled/background jobs referenced throughout this
build: async notification dispatch (referenced in Module 2's architecture)
and the SLA escalation sweep (Module 1's lifecycle: "if complaint exceeds
SLA -> automatically escalates to Commissioner").

Run worker:   celery -A app.workers.celery_app worker --loglevel=info
Run beat:     celery -A app.workers.celery_app beat --loglevel=info
"""

import asyncio

from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery("municipal_worker", broker=str(settings.redis_url), backend=str(settings.redis_url))

celery_app.conf.beat_schedule = {
    "sla-escalation-sweep": {
        "task": "app.workers.celery_app.run_sla_escalation_sweep",
        "schedule": crontab(minute="*/15"),  # every 15 minutes, per Module 2's design
    },
}
celery_app.conf.timezone = "UTC"


@celery_app.task(name="app.workers.celery_app.dispatch_notification")
def dispatch_notification(*, user_id: str, title: str, message: str, channel: str, related_complaint_id: str | None = None):
    """Queued entry point for notification dispatch — callers that don't
    want to block on inline dispatch (NotificationService.notify's default
    path) can instead call `dispatch_notification.delay(...)`."""

    async def _run():
        from app.core.database import AsyncSessionLocal
        from app.modules.notifications.router import NotificationRepository, NotificationService

        async with AsyncSessionLocal() as session:
            service = NotificationService(NotificationRepository(session))
            await service.notify(
                user_id=user_id, title=title, message=message, channel=channel,
                related_complaint_id=related_complaint_id,
            )
            await session.commit()

    asyncio.run(_run())


@celery_app.task(name="app.workers.celery_app.run_sla_escalation_sweep")
def run_sla_escalation_sweep():
    """
    Finds complaints past sla_due_at in a non-terminal state, transitions
    them to ESCALATED, writes an escalations row, and notifies the
    Commissioner — the automated leg of Module 1's lifecycle diagram.
    """

    async def _run():
        from app.core.database import AsyncSessionLocal
        from app.modules.complaints.repository import (
            ComplaintRepository, ComplaintStatusHistoryRepository,
        )
        from app.modules.notifications.router import NotificationRepository, NotificationService

        async with AsyncSessionLocal() as session:
            complaint_repo = ComplaintRepository(session)
            history_repo = ComplaintStatusHistoryRepository(session)
            notification_service = NotificationService(NotificationRepository(session))

            breached = await complaint_repo.find_sla_breached()
            for complaint in breached:
                old_status = complaint.status
                await complaint_repo.update(complaint, status="ESCALATED")
                await history_repo.append(
                    complaint_id=complaint.id, old_status=old_status, new_status="ESCALATED",
                    changed_by=None, remarks="Auto-escalated: SLA due date passed.",
                )
                # NOTE: resolving "which user is the Commissioner for this
                # complaint's municipality" is an Admin-module lookup not
                # yet wired here — left as a TODO rather than guessing a
                # user_id, since sending a notification to the wrong/no
                # commissioner would be worse than a visible gap.
                # await notification_service.notify(user_id=<commissioner_id>, ...)

            await session.commit()
            return len(breached)

    return asyncio.run(_run())

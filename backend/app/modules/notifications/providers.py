"""
app/modules/notifications/providers.py

Channel-dispatch abstraction. One interface, swappable implementations —
the console provider is what's active by default (safe for every
environment including this sandbox); real Twilio/SES/FCM providers plug
in behind the same interface without touching call sites.
"""

from abc import ABC, abstractmethod

from app.core.logging_config import get_logger

logger = get_logger("notifications")


class NotificationProvider(ABC):
    @abstractmethod
    async def send(self, *, recipient: str, title: str, message: str) -> bool:
        """Returns True on successful dispatch (or successful hand-off to a
        queue), False on failure. Never raises — a notification failure must
        never break the calling workflow (e.g. a complaint's status change)."""


class ConsoleNotificationProvider(NotificationProvider):
    """Default/dev provider — logs instead of sending. Swap for
    SmsProvider/EmailProvider/PushProvider (Twilio, SES, FCM) in staging/prod
    via a factory keyed off settings, not by changing call sites."""

    async def send(self, *, recipient: str, title: str, message: str) -> bool:
        logger.info("notification_dispatched", recipient=recipient, title=title, message=message)
        return True


def get_provider_for_channel(channel: str) -> NotificationProvider:
    # Real implementation would branch on channel (SMS -> Twilio, EMAIL -> SES,
    # PUSH -> FCM) via settings-driven provider selection. All channels route
    # to the console provider here since no real credentials exist in this
    # environment — swapping this factory's body is the entire integration
    # surface for going live with real providers.
    return ConsoleNotificationProvider()

"""
app/modules/complaints/ai_client.py

Client for the separate AI Inference Service (Module 13 builds the service
itself; this is the caller-side interface, defined now so the Complaint
module's submission flow is complete end-to-end rather than half-wired).

Graceful degradation: if the AI service is slow/unreachable, the complaint
is still created — category falls back to a citizen-confirmable "Other"
placeholder, priority defaults to MEDIUM, and the failure is logged. A
citizen should never be blocked from filing a complaint because a model
server hiccupped.
"""

import httpx

from app.core.config import get_settings
from app.core.logging_config import get_logger

settings = get_settings()
logger = get_logger("ai_client")


class AIClassificationResult:
    def __init__(
        self,
        category_hint: str | None,
        confidence: float | None,
        priority_hint: str,
        summary: str | None,
        duplicate_candidate_ids: list[str],
    ):
        self.category_hint = category_hint
        self.confidence = confidence
        self.priority_hint = priority_hint
        self.summary = summary
        self.duplicate_candidate_ids = duplicate_candidate_ids


async def classify_complaint_image(
    *, image_bytes: bytes, description: str, latitude: float, longitude: float
) -> AIClassificationResult:
    try:
        async with httpx.AsyncClient(timeout=settings.ai_service_timeout_seconds) as client:
            response = await client.post(
                f"{settings.ai_service_base_url}/classify",
                files={"image": ("upload.jpg", image_bytes, "image/jpeg")},
                data={"description": description, "latitude": latitude, "longitude": longitude},
            )
            response.raise_for_status()
            data = response.json()
            return AIClassificationResult(
                category_hint=data.get("category"),
                confidence=data.get("confidence"),
                priority_hint=data.get("priority", "MEDIUM"),
                summary=data.get("summary"),
                duplicate_candidate_ids=data.get("duplicate_candidate_ids", []),
            )
    except (httpx.HTTPError, httpx.TimeoutException) as exc:
        logger.warning("ai_service_unavailable", error=str(exc))
        return AIClassificationResult(
            category_hint=None,
            confidence=None,
            priority_hint="MEDIUM",
            summary=None,
            duplicate_candidate_ids=[],
        )

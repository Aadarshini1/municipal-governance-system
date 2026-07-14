"""
app/modules/complaints/service.py

Orchestrates complaint submission (citizen profile, GIS ward detection, AI
classification, SLA computation, image storage) and status transitions.
"""

from datetime import datetime, timezone

from app.core.exceptions import NotFoundError, PermissionDeniedError, ValidationFailedError
from app.core.object_storage import build_object_key, upload_bytes
from app.modules.citizens.models import CitizenService
from app.modules.complaints.ai_client import classify_complaint_image
from app.modules.complaints.repository import (
    ComplaintImageRepository,
    ComplaintRepository,
    ComplaintStatusHistoryRepository,
)
from app.modules.complaints.schemas import ComplaintCreate, VALID_STATUSES
from app.modules.complaints.sla import SLARepository, compute_sla_due_at
from gis_module.ward_detection_service import WardDetectionService  # Module 5

# Allowed forward transitions (Module 1's lifecycle). REOPENED is reachable
# only from RESOLVED/CLOSED (citizen-triggered re-open within a grace
# window — router-level concern, not enforced here beyond the graph).
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "PENDING_CLASSIFICATION": {"OPEN", "REJECTED"},
    "OPEN": {"ASSIGNED", "ESCALATED", "REJECTED"},
    "ASSIGNED": {"IN_PROGRESS", "ESCALATED"},
    "IN_PROGRESS": {"PENDING_APPROVAL", "ESCALATED"},
    "PENDING_APPROVAL": {"RESOLVED", "IN_PROGRESS"},  # councillor can bounce back if proof is inadequate
    "RESOLVED": {"CLOSED", "REOPENED"},
    "CLOSED": {"REOPENED"},
    "ESCALATED": {"ASSIGNED", "IN_PROGRESS", "RESOLVED"},
    "REOPENED": {"ASSIGNED", "OPEN"},
    "REJECTED": set(),
}


class ComplaintService:
    def __init__(
        self,
        repository: ComplaintRepository,
        image_repository: ComplaintImageRepository,
        history_repository: ComplaintStatusHistoryRepository,
        citizen_service: CitizenService,
        sla_repository: SLARepository,
        ward_detection_service: WardDetectionService,
        councillor_repository=None,
        notification_service=None,
    ):
        self.repository = repository
        self.image_repository = image_repository
        self.history_repository = history_repository
        self.citizen_service = citizen_service
        self.sla_repository = sla_repository
        self.ward_detection_service = ward_detection_service
        self.councillor_repository = councillor_repository
        self.notification_service = notification_service

    async def submit_complaint(
        self, *, user_id: str, data: ComplaintCreate, image_bytes: bytes, image_content_type: str
    ):
        citizen = await self.citizen_service.get_or_create_profile(
            user_id=user_id, full_name=data.full_name or "Citizen"
        )

        # Ward is resolved server-side from GPS — never trusted from client input.
        ward_result = self.ward_detection_service.detect_ward(data.latitude, data.longitude)

        # AI classification — graceful degradation built into the client itself.
        ai_result = await classify_complaint_image(
            image_bytes=image_bytes,
            description=data.description,
            latitude=data.latitude,
            longitude=data.longitude,
        )

        category_id = None  # AI returns a hint string; resolving to an actual
        # complaint_categories.id requires a name->id lookup which belongs to
        # the categories/admin module — left as None here with the AI hint
        # stored in ai_summary so a human (citizen/councillor) can confirm
        # the category via a separate PATCH, rather than guessing a wrong FK.

        sla_config = await self.sla_repository.get(category_id=category_id, priority=ai_result.priority_hint)
        sla_due_at = compute_sla_due_at(sla_config=sla_config, priority=ai_result.priority_hint)

        status = "OPEN" if ward_result.ward_id is not None else "PENDING_CLASSIFICATION"
        # PENDING_CLASSIFICATION here doubles as "needs manual ward assignment"
        # when GIS couldn't resolve a ward (Module 5, section 3.2's edge case) —
        # an admin queue filters on this status + ward_id IS NULL.

        complaint = await self.repository.create(
            citizen_id=citizen.id,
            category_id=category_id,
            ward_id=ward_result.ward_id,
            description=data.description,
            latitude=data.latitude,
            longitude=data.longitude,
            ai_confidence=ai_result.confidence,
            priority=ai_result.priority_hint,
            status=status,
            ai_summary=ai_result.summary or f"AI category hint: {ai_result.category_hint or 'unavailable'}",
            sla_due_at=sla_due_at,
        )

        await self.history_repository.append(
            complaint_id=complaint.id, old_status=None, new_status=status, changed_by=user_id,
            remarks="Complaint filed by citizen." if status == "OPEN" else "Awaiting manual ward assignment (GPS outside known ward boundaries).",
        )

        key = build_object_key(entity="complaints", entity_id=complaint.id, original_filename="upload.jpg")
        upload_bytes(key=key, data=image_bytes, content_type=image_content_type)
        await self.image_repository.create(
            complaint_id=complaint.id, image_url=key, image_type="CITIZEN_UPLOAD", uploaded_by=user_id
        )

        # Module 10: notify the ward's councillor now that routing is resolved.
        # Both dependencies are optional (None-checked) so this service still
        # works in isolation (e.g. in tests, or if a caller doesn't wire
        # notifications) — degrade gracefully rather than hard-require them.
        if status == "OPEN" and self.councillor_repository is not None and self.notification_service is not None:
            councillor = await self.councillor_repository.get_by_ward_id(ward_result.ward_id)
            if councillor is not None:
                await self.notification_service.notify(
                    user_id=councillor.user_id,
                    title="New complaint in your ward",
                    message=f"A new {ai_result.priority_hint.lower()}-priority complaint was filed and needs assignment.",
                    channel="IN_APP",
                    related_complaint_id=complaint.id,
                )

        # NOTE: duplicate-candidate linking (via repository.find_nearby_same_category)
        # is wired in Module 13 (AI Integration) once category_id resolution
        # (name hint -> FK) is built out — deferred here for the same reason
        # category_id itself is deferred above.

        return complaint

    async def get_complaint(self, complaint_id: str):
        complaint = await self.repository.get_by_id(complaint_id)
        if complaint is None:
            raise NotFoundError(f"Complaint {complaint_id} not found.")
        return complaint

    async def get_complaint_for_citizen(self, complaint_id: str, citizen_id: str):
        complaint = await self.get_complaint(complaint_id)
        if complaint.citizen_id != citizen_id:
            raise PermissionDeniedError("This complaint does not belong to you.")
        return complaint

    async def list_my_complaints(self, citizen_id: str, offset: int, limit: int):
        return await self.repository.list_by_citizen(citizen_id, offset, limit)

    async def list_ward_complaints(self, ward_id: int, status: str | None, offset: int, limit: int):
        return await self.repository.list_by_ward(ward_id, status, offset, limit)

    async def transition_status(
        self, *, complaint_id: str, new_status: str, changed_by: str, remarks: str | None = None
    ):
        if new_status not in VALID_STATUSES:
            raise ValidationFailedError(f"'{new_status}' is not a recognized complaint status.")

        complaint = await self.get_complaint(complaint_id)
        allowed = ALLOWED_TRANSITIONS.get(complaint.status, set())
        if new_status not in allowed:
            raise ValidationFailedError(
                f"Cannot move complaint from '{complaint.status}' to '{new_status}'.",
                allowed_transitions=sorted(allowed),
            )

        old_status = complaint.status
        updates = {"status": new_status}
        if new_status == "RESOLVED":
            updates["resolved_at"] = datetime.now(timezone.utc)
        if new_status == "CLOSED":
            updates["closed_at"] = datetime.now(timezone.utc)

        complaint = await self.repository.update(complaint, **updates)
        await self.history_repository.append(
            complaint_id=complaint.id, old_status=old_status, new_status=new_status,
            changed_by=changed_by, remarks=remarks,
        )
        return complaint

    async def get_status_history(self, complaint_id: str):
        await self.get_complaint(complaint_id)  # 404s if missing
        return await self.history_repository.list_for_complaint(complaint_id)

    async def get_images(self, complaint_id: str):
        await self.get_complaint(complaint_id)
        return await self.image_repository.list_for_complaint(complaint_id)

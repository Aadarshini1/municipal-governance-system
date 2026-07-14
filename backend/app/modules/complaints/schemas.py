"""app/modules/complaints/schemas.py"""

from datetime import datetime

from pydantic import BaseModel, Field

from app.common.base_schema import ORMBaseModel

# Fixed status sequence, enforced by the service layer's transition guard
# (see service.py's ALLOWED_TRANSITIONS) — matches Module 1's lifecycle.
VALID_STATUSES = [
    "PENDING_CLASSIFICATION", "OPEN", "ASSIGNED", "IN_PROGRESS",
    "PENDING_APPROVAL", "RESOLVED", "CLOSED", "ESCALATED", "REOPENED", "REJECTED",
]


class ComplaintCreate(BaseModel):
    description: str = Field(..., min_length=10, max_length=2000)
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    accuracy_meters: float | None = Field(default=None, description="GPS accuracy from device, if available")
    full_name: str | None = Field(
        default=None, description="Used to create the citizen profile on first submission if it doesn't exist yet"
    )


class ComplaintRead(ORMBaseModel):
    id: str
    citizen_id: str
    category_id: int | None
    ward_id: int | None
    description: str
    latitude: float
    longitude: float
    ai_confidence: float | None
    priority: str
    status: str
    ai_summary: str | None
    sla_due_at: datetime | None
    created_at: datetime
    updated_at: datetime


class StatusHistoryEntry(ORMBaseModel):
    old_status: str | None
    new_status: str
    remarks: str | None
    created_at: datetime


class ComplaintImageRead(ORMBaseModel):
    id: str
    image_type: str
    created_at: datetime
    presigned_url: str  # populated by the router, not the ORM directly

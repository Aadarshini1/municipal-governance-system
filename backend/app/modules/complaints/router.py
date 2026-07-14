"""
app/modules/complaints/router.py
"""

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import CurrentUser, get_current_user, require_role
from app.core.exceptions import ValidationFailedError
from app.core.object_storage import get_presigned_url
from app.common.pagination import PagedResponse, PageParams
from app.modules.citizens.models import CitizenRepository, CitizenService
from app.modules.complaints.repository import (
    ComplaintImageRepository,
    ComplaintRepository,
    ComplaintStatusHistoryRepository,
)
from app.modules.complaints.schemas import ComplaintCreate, ComplaintImageRead, ComplaintRead, StatusHistoryEntry
from app.modules.complaints.service import ComplaintService
from app.modules.complaints.sla import SLARepository
from app.modules.gis.instance import get_ward_detection_service
from app.modules.admin.router import CouncillorRepository
from app.modules.notifications.router import NotificationRepository, NotificationService

router = APIRouter(prefix="/complaints", tags=["Complaints"])

MAX_IMAGE_BYTES = 8 * 1024 * 1024  # 8MB — citizen phone photos, not raw video frames
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}


def get_complaint_service(session: AsyncSession = Depends(get_db)) -> ComplaintService:
    return ComplaintService(
        repository=ComplaintRepository(session),
        image_repository=ComplaintImageRepository(session),
        history_repository=ComplaintStatusHistoryRepository(session),
        citizen_service=CitizenService(CitizenRepository(session)),
        sla_repository=SLARepository(session),
        ward_detection_service=get_ward_detection_service(),
        councillor_repository=CouncillorRepository(session),
        notification_service=NotificationService(NotificationRepository(session)),
    )


@router.post("", response_model=ComplaintRead, status_code=status.HTTP_201_CREATED)
async def submit_complaint(
    description: str = Form(..., min_length=10, max_length=2000),
    latitude: float = Form(...),
    longitude: float = Form(...),
    accuracy_meters: float | None = Form(default=None),
    full_name: str | None = Form(default=None),
    image: UploadFile = File(...),
    current_user: CurrentUser = Depends(get_current_user),
    service: ComplaintService = Depends(get_complaint_service),
):
    if image.content_type not in ALLOWED_IMAGE_TYPES:
        raise ValidationFailedError(f"Unsupported image type: {image.content_type}")

    image_bytes = await image.read()
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise ValidationFailedError("Image exceeds the 8MB upload limit.")

    data = ComplaintCreate(
        description=description, latitude=latitude, longitude=longitude,
        accuracy_meters=accuracy_meters, full_name=full_name,
    )
    return await service.submit_complaint(
        user_id=current_user.id, data=data, image_bytes=image_bytes, image_content_type=image.content_type
    )


@router.get("/me", response_model=PagedResponse[ComplaintRead])
async def list_my_complaints(
    params: PageParams = Depends(),
    current_user: CurrentUser = Depends(get_current_user),
    service: ComplaintService = Depends(get_complaint_service),
    session: AsyncSession = Depends(get_db),
):
    citizen = await CitizenRepository(session).get_by_user_id(current_user.id)
    if citizen is None:
        return PagedResponse.build([], 0, params)
    items, total = await service.list_my_complaints(citizen.id, params.offset, params.page_size)
    return PagedResponse.build(items, total, params)


@router.get("/ward/{ward_id}", response_model=PagedResponse[ComplaintRead])
async def list_ward_complaints(
    ward_id: int,
    complaint_status: str | None = None,
    params: PageParams = Depends(),
    _: CurrentUser = Depends(require_role("COUNCILLOR", "COMMISSIONER", "ADMIN")),
    service: ComplaintService = Depends(get_complaint_service),
):
    items, total = await service.list_ward_complaints(ward_id, complaint_status, params.offset, params.page_size)
    return PagedResponse.build(items, total, params)


@router.get("/{complaint_id}", response_model=ComplaintRead)
async def get_complaint(
    complaint_id: str,
    service: ComplaintService = Depends(get_complaint_service),
):
    return await service.get_complaint(complaint_id)


@router.get("/{complaint_id}/history", response_model=list[StatusHistoryEntry])
async def get_status_history(
    complaint_id: str,
    service: ComplaintService = Depends(get_complaint_service),
):
    return await service.get_status_history(complaint_id)


@router.get("/{complaint_id}/images", response_model=list[ComplaintImageRead])
async def get_images(
    complaint_id: str,
    service: ComplaintService = Depends(get_complaint_service),
):
    images = await service.get_images(complaint_id)
    return [
        ComplaintImageRead(
            id=img.id, image_type=img.image_type, created_at=img.created_at,
            presigned_url=get_presigned_url(key=img.image_url),
        )
        for img in images
    ]

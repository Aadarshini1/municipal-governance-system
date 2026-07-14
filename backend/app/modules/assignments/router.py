"""app/modules/assignments/router.py"""

from fastapi import APIRouter, Depends, File, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.pagination import PagedResponse, PageParams
from app.core.database import get_db
from app.core.dependencies import CurrentUser, get_current_user, require_role
from app.core.exceptions import ValidationFailedError
from app.modules.assignments.otp import WorkerArrivalOtpRepository
from app.modules.assignments.repository import AssignmentRepository, WorkerRepository
from app.modules.assignments.service import AssignmentService
from app.modules.citizens.models import CitizenRepository, CitizenService
from app.modules.complaints.repository import (
    ComplaintImageRepository, ComplaintRepository, ComplaintStatusHistoryRepository,
)
from app.modules.complaints.service import ComplaintService
from app.modules.complaints.sla import SLARepository
from app.modules.gis.instance import get_ward_detection_service
from app.modules.notifications.router import NotificationRepository, NotificationService

router = APIRouter(prefix="/assignments", tags=["Assignments"])


class AssignRequest(BaseModel):
    complaint_id: str
    worker_id: str


class OtpVerifyBody(BaseModel):
    otp_code: str = Field(..., min_length=4, max_length=8)


class RejectClosureBody(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500)


def get_assignment_service(session: AsyncSession = Depends(get_db)) -> AssignmentService:
    complaint_service = ComplaintService(
        repository=ComplaintRepository(session),
        image_repository=ComplaintImageRepository(session),
        history_repository=ComplaintStatusHistoryRepository(session),
        citizen_service=CitizenService(CitizenRepository(session)),
        sla_repository=SLARepository(session),
        ward_detection_service=get_ward_detection_service(),
    )
    return AssignmentService(
        assignment_repository=AssignmentRepository(session),
        worker_repository=WorkerRepository(session),
        otp_repository=WorkerArrivalOtpRepository(session),
        complaint_service=complaint_service,
        complaint_image_repository=ComplaintImageRepository(session),
    )


@router.post("", status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_role("COUNCILLOR", "ADMIN"))])
async def assign_worker(
    payload: AssignRequest,
    current_user: CurrentUser = Depends(get_current_user),
    service: AssignmentService = Depends(get_assignment_service),
):
    return await service.assign_worker(
        complaint_id=payload.complaint_id, worker_id=payload.worker_id, assigned_by=current_user.id
    )


@router.get("/my-jobs", dependencies=[Depends(require_role("WORKER"))])
async def list_my_jobs(
    params: PageParams = Depends(),
    current_user: CurrentUser = Depends(get_current_user),
    service: AssignmentService = Depends(get_assignment_service),
):
    items, total = await service.list_my_jobs(current_user.id, params.offset, params.page_size)
    return PagedResponse.build(items, total, params)


@router.post("/{complaint_id}/trigger-arrival-otp", status_code=status.HTTP_204_NO_CONTENT,
             dependencies=[Depends(require_role("WORKER"))])
async def trigger_arrival_otp(
    complaint_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    service: AssignmentService = Depends(get_assignment_service),
    session: AsyncSession = Depends(get_db),
):
    await service.trigger_arrival_otp(complaint_id=complaint_id, worker_user_id=current_user.id)

    complaint_repo = ComplaintRepository(session)
    citizen_repo = CitizenRepository(session)
    complaint = await complaint_repo.get_by_id(complaint_id)
    citizen = await citizen_repo.get_by_id(complaint.citizen_id)
    notification_service = NotificationService(NotificationRepository(session))
    await notification_service.notify(
        user_id=citizen.user_id,
        title="Worker has arrived",
        message="Share the verification code shown in your app with the field worker to confirm arrival.",
        channel="SMS",
        related_complaint_id=complaint_id,
    )


@router.post("/{complaint_id}/verify-arrival-otp", status_code=status.HTTP_204_NO_CONTENT,
             dependencies=[Depends(require_role("WORKER"))])
async def verify_arrival_otp(
    complaint_id: str,
    payload: OtpVerifyBody,
    current_user: CurrentUser = Depends(get_current_user),
    service: AssignmentService = Depends(get_assignment_service),
):
    await service.verify_arrival_otp(complaint_id=complaint_id, worker_user_id=current_user.id, otp_code=payload.otp_code)


@router.post("/{complaint_id}/before-photo", status_code=status.HTTP_204_NO_CONTENT,
             dependencies=[Depends(require_role("WORKER"))])
async def upload_before_photo(
    complaint_id: str,
    image: UploadFile = File(...),
    current_user: CurrentUser = Depends(get_current_user),
    service: AssignmentService = Depends(get_assignment_service),
):
    if image.content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise ValidationFailedError(f"Unsupported image type: {image.content_type}")
    image_bytes = await image.read()
    await service.upload_before_photo(
        complaint_id=complaint_id, worker_user_id=current_user.id, image_bytes=image_bytes, content_type=image.content_type
    )


@router.post("/{complaint_id}/after-photo", status_code=status.HTTP_204_NO_CONTENT,
             dependencies=[Depends(require_role("WORKER"))])
async def upload_after_photo(
    complaint_id: str,
    image: UploadFile = File(...),
    current_user: CurrentUser = Depends(get_current_user),
    service: AssignmentService = Depends(get_assignment_service),
):
    if image.content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise ValidationFailedError(f"Unsupported image type: {image.content_type}")
    image_bytes = await image.read()
    await service.upload_after_photo(
        complaint_id=complaint_id, worker_user_id=current_user.id, image_bytes=image_bytes, content_type=image.content_type
    )


@router.post("/{complaint_id}/approve-closure", status_code=status.HTTP_204_NO_CONTENT,
             dependencies=[Depends(require_role("COUNCILLOR"))])
async def approve_closure(
    complaint_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    service: AssignmentService = Depends(get_assignment_service),
):
    await service.approve_closure(complaint_id=complaint_id, councillor_user_id=current_user.id)


@router.post("/{complaint_id}/reject-closure", status_code=status.HTTP_204_NO_CONTENT,
             dependencies=[Depends(require_role("COUNCILLOR"))])
async def reject_closure(
    complaint_id: str,
    payload: RejectClosureBody,
    current_user: CurrentUser = Depends(get_current_user),
    service: AssignmentService = Depends(get_assignment_service),
):
    await service.reject_closure(complaint_id=complaint_id, councillor_user_id=current_user.id, reason=payload.reason)

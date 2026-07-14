"""
app/modules/assignments/service.py

Orchestrates: councillor assigns worker -> worker triggers citizen OTP on
arrival -> worker uploads before photo (IN_PROGRESS) -> uploads after photo
(PENDING_APPROVAL) -> councillor approves (RESOLVED) or bounces back
(IN_PROGRESS). Mirrors Module 1's lifecycle diagram exactly.
"""

from app.core.exceptions import ConflictError, NotFoundError, ValidationFailedError
from app.core.object_storage import build_object_key, upload_bytes
from app.modules.assignments.otp import (
    OTP_MAX_ATTEMPTS,
    WorkerArrivalOtpRepository,
    issue_worker_arrival_otp,
)
from app.modules.assignments.repository import AssignmentRepository, WorkerRepository
from app.modules.complaints.service import ComplaintService
from datetime import datetime, timezone

from app.core.security import verify_otp_code


class AssignmentService:
    def __init__(
        self,
        assignment_repository: AssignmentRepository,
        worker_repository: WorkerRepository,
        otp_repository: WorkerArrivalOtpRepository,
        complaint_service: ComplaintService,
        complaint_image_repository,
    ):
        self.assignment_repository = assignment_repository
        self.worker_repository = worker_repository
        self.otp_repository = otp_repository
        self.complaint_service = complaint_service
        self.complaint_image_repository = complaint_image_repository

    async def assign_worker(self, *, complaint_id: str, worker_id: str, assigned_by: str):
        existing_active = await self.assignment_repository.get_active_for_complaint(complaint_id)
        if existing_active is not None:
            raise ConflictError("This complaint already has an active assignment. Reassign explicitly.")

        worker = await self.worker_repository.get_by_id(worker_id)
        if worker is None:
            raise NotFoundError(f"Worker {worker_id} not found.")

        assignment = await self.assignment_repository.create(
            complaint_id=complaint_id, worker_id=worker_id, assigned_by=assigned_by, status="ACTIVE"
        )
        await self.worker_repository.update(worker, availability_status="BUSY")
        await self.complaint_service.transition_status(
            complaint_id=complaint_id, new_status="ASSIGNED", changed_by=assigned_by,
            remarks=f"Assigned to worker {worker_id}.",
        )
        return assignment

    async def trigger_arrival_otp(self, *, complaint_id: str, worker_user_id: str) -> None:
        assignment = await self._get_active_assignment_for_worker(complaint_id, worker_user_id)
        complaint = await self.complaint_service.get_complaint(complaint_id)
        await issue_worker_arrival_otp(
            self.otp_repository, citizen_id=complaint.citizen_id, complaint_id=complaint_id
        )
        # Dispatch to citizen via Notification module happens at the router
        # layer (needs the citizen's user_id, which the notification service
        # — not this assignment-focused service — is responsible for resolving).

    async def verify_arrival_otp(self, *, complaint_id: str, worker_user_id: str, otp_code: str) -> None:
        await self._get_active_assignment_for_worker(complaint_id, worker_user_id)

        otp = await self.otp_repository.get_latest_active(complaint_id=complaint_id)
        if otp is None:
            raise ValidationFailedError("No pending arrival verification for this complaint.")
        if otp.attempt_count >= OTP_MAX_ATTEMPTS:
            raise ValidationFailedError("Too many incorrect attempts. Ask the citizen to request a new code.")
        if datetime.now(timezone.utc) > otp.expires_at.replace(tzinfo=timezone.utc):
            raise ValidationFailedError("Verification code expired.")
        if not verify_otp_code(otp_code, otp.otp_code_hash):
            await self.otp_repository.increment_attempt(otp)
            raise ValidationFailedError("Incorrect verification code.")

        await self.otp_repository.mark_verified(otp)

    async def upload_before_photo(self, *, complaint_id: str, worker_user_id: str, image_bytes: bytes, content_type: str):
        await self._get_active_assignment_for_worker(complaint_id, worker_user_id)
        key = build_object_key(entity="complaints", entity_id=complaint_id, original_filename="before.jpg")
        upload_bytes(key=key, data=image_bytes, content_type=content_type)
        await self.complaint_image_repository.create(
            complaint_id=complaint_id, image_url=key, image_type="WORKER_BEFORE", uploaded_by=worker_user_id
        )
        await self.complaint_service.transition_status(
            complaint_id=complaint_id, new_status="IN_PROGRESS", changed_by=worker_user_id,
            remarks="Worker uploaded before-work photo.",
        )

    async def upload_after_photo(self, *, complaint_id: str, worker_user_id: str, image_bytes: bytes, content_type: str):
        assignment = await self._get_active_assignment_for_worker(complaint_id, worker_user_id)
        key = build_object_key(entity="complaints", entity_id=complaint_id, original_filename="after.jpg")
        upload_bytes(key=key, data=image_bytes, content_type=content_type)
        await self.complaint_image_repository.create(
            complaint_id=complaint_id, image_url=key, image_type="WORKER_AFTER", uploaded_by=worker_user_id
        )
        await self.complaint_service.transition_status(
            complaint_id=complaint_id, new_status="PENDING_APPROVAL", changed_by=worker_user_id,
            remarks="Worker uploaded after-work photo — awaiting councillor approval.",
        )

    async def approve_closure(self, *, complaint_id: str, councillor_user_id: str):
        await self.complaint_service.transition_status(
            complaint_id=complaint_id, new_status="RESOLVED", changed_by=councillor_user_id,
            remarks="Councillor approved closure.",
        )
        assignment = await self.assignment_repository.get_active_for_complaint(complaint_id)
        if assignment is not None:
            await self.assignment_repository.update(assignment, status="COMPLETED", completed_at=datetime.now(timezone.utc))
            worker = await self.worker_repository.get_by_id(assignment.worker_id)
            if worker is not None:
                await self.worker_repository.update(worker, availability_status="AVAILABLE")

    async def reject_closure(self, *, complaint_id: str, councillor_user_id: str, reason: str):
        await self.complaint_service.transition_status(
            complaint_id=complaint_id, new_status="IN_PROGRESS", changed_by=councillor_user_id,
            remarks=f"Councillor rejected closure: {reason}",
        )

    async def list_my_jobs(self, worker_user_id: str, offset: int, limit: int):
        worker = await self.worker_repository.get_by_user_id(worker_user_id)
        if worker is None:
            raise NotFoundError("No worker profile found for this account.")
        return await self.assignment_repository.list_active_for_worker(worker.id, offset, limit)

    async def _get_active_assignment_for_worker(self, complaint_id: str, worker_user_id: str):
        worker = await self.worker_repository.get_by_user_id(worker_user_id)
        if worker is None:
            raise NotFoundError("No worker profile found for this account.")
        assignment = await self.assignment_repository.get_active_for_complaint(complaint_id)
        if assignment is None or assignment.worker_id != worker.id:
            raise NotFoundError("No active assignment for this complaint and worker.")
        return assignment

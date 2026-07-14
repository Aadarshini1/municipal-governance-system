"""
app/modules/assignments/otp.py

Worker-arrival OTP, using the *original* Module 3 otp_verifications shape
(citizen_id + complaint_id) — unlike Module 8's auth OTPs which use the
user_id column added by migration 0002. This is the use case
otp_verifications was originally designed for.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import generate_otp, hash_otp, verify_otp_code
from app.modules.auth.models import OtpVerification

OTP_EXPIRY_MINUTES = 10
OTP_MAX_ATTEMPTS = 5


class WorkerArrivalOtpRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, *, citizen_id: str, complaint_id: str, otp_code_hash: str, expires_at: datetime):
        row = OtpVerification(
            citizen_id=citizen_id, complaint_id=complaint_id, purpose="WORKER_ARRIVAL",
            otp_code_hash=otp_code_hash, expires_at=expires_at,
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def get_latest_active(self, *, complaint_id: str):
        stmt = (
            select(OtpVerification)
            .where(
                OtpVerification.complaint_id == complaint_id,
                OtpVerification.purpose == "WORKER_ARRIVAL",
                OtpVerification.verified_at.is_(None),
            )
            .order_by(OtpVerification.created_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def increment_attempt(self, otp: OtpVerification):
        otp.attempt_count += 1
        await self.session.flush()

    async def mark_verified(self, otp: OtpVerification):
        otp.verified_at = datetime.now(timezone.utc)
        await self.session.flush()


async def issue_worker_arrival_otp(repo: WorkerArrivalOtpRepository, *, citizen_id: str, complaint_id: str) -> str:
    otp_code = generate_otp()
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=OTP_EXPIRY_MINUTES)
    await repo.create(
        citizen_id=citizen_id, complaint_id=complaint_id, otp_code_hash=hash_otp(otp_code), expires_at=expires_at
    )
    # Handed to the Notification module to SMS the citizen — never logged/returned in a response body.
    return otp_code

"""
app/modules/auth/schemas.py

Request/response contracts for registration, login, token refresh, logout,
and OTP request/verify flows.
"""

from pydantic import BaseModel, EmailStr, Field, model_validator

from app.common.base_schema import ORMBaseModel


class RegisterRequest(BaseModel):
    """Citizen self-registration. Other roles (councillor/worker/commissioner/
    admin) are provisioned by an Admin via the Admin module (Module 8's
    router restricts role selection here to CITIZEN only — see service.py)."""

    email: EmailStr | None = None
    phone: str | None = Field(default=None, pattern=r"^\+?[0-9]{7,15}$")
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=150)

    @model_validator(mode="after")
    def require_email_or_phone(self):
        if not self.email and not self.phone:
            raise ValueError("At least one of email or phone is required.")
        return self


class LoginRequest(BaseModel):
    identifier: str = Field(..., description="Email or phone")
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class OtpRequest(BaseModel):
    purpose: str = Field(..., pattern="^(PHONE_VERIFICATION|PASSWORD_RESET)$")


class OtpVerifyRequest(BaseModel):
    purpose: str = Field(..., pattern="^(PHONE_VERIFICATION|PASSWORD_RESET)$")
    otp_code: str = Field(..., min_length=4, max_length=8)
    new_password: str | None = Field(default=None, min_length=8, max_length=128)


class UserRead(ORMBaseModel):
    id: str
    email: str | None
    phone: str | None
    role_id: int
    status: str
    is_phone_verified: bool

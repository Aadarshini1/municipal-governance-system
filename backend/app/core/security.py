"""
app/core/security.py

Password hashing and JWT encode/decode helpers. Kept framework-agnostic
(no FastAPI imports) so it's trivially unit-testable in isolation.

Full auth flow (login endpoint, refresh-token rotation, RBAC dependency)
is built in Module 8 — this module only provides the low-level primitives.
"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import get_settings

settings = get_settings()

# bcrypt: intentionally slow, industry-standard for password hashing.
_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(plain_password: str) -> str:
    return _pwd_context.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return _pwd_context.verify(plain_password, hashed_password)


def create_access_token(subject: str, role: str, extra_claims: dict[str, Any] | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def create_refresh_token(subject: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "type": "refresh",
        "iat": now,
        "exp": now + timedelta(days=settings.refresh_token_expire_days),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


class TokenError(Exception):
    """Raised for any invalid/expired/malformed token — caller maps to 401."""


def decode_token(token: str, expected_type: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except JWTError as exc:
        raise TokenError(f"Invalid token: {exc}") from exc

    if payload.get("type") != expected_type:
        raise TokenError(f"Expected a {expected_type} token, got {payload.get('type')}")

    return payload


# --- OTP primitives ---
#
# OTPs are deliberately hashed with HMAC-SHA256 (fast) rather than bcrypt
# (slow). Bcrypt's cost factor defends against offline brute-forcing of a
# *leaked hash* — but a 6-digit OTP's real protection is its short
# `expires_at` window and the `attempt_count` lockout enforced in the
# repository/service layer, not hash-function slowness. Using bcrypt here
# would only add latency without adding meaningful security for this
# specific, short-lived, rate-limited secret.

def generate_otp(length: int = 6) -> str:
    """Cryptographically random numeric OTP, e.g. '048213'. Uses `secrets`,
    never `random`, since this is a security-sensitive code."""
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


def hash_otp(otp_code: str) -> str:
    return hmac.new(settings.jwt_secret_key.encode(), otp_code.encode(), hashlib.sha256).hexdigest()


def verify_otp_code(otp_code: str, otp_hash: str) -> bool:
    computed = hash_otp(otp_code)
    return hmac.compare_digest(computed, otp_hash)  # constant-time comparison

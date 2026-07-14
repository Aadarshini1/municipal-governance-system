"""
app/core/exceptions.py

Domain-level exceptions and their mapping to HTTP responses. Services/
repositories raise these typed exceptions; they never raise raw
HTTPException — that keeps business logic decoupled from the transport
layer (a service could be reused by a CLI script or background job, not
just an HTTP route, without dragging FastAPI-specific types into it).

Registered onto the FastAPI app in app/main.py.
"""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse


class DomainError(Exception):
    """Base class for all expected, typed application errors."""
    http_status: int = status.HTTP_400_BAD_REQUEST
    error_code: str = "DOMAIN_ERROR"

    def __init__(self, message: str, **context):
        super().__init__(message)
        self.message = message
        self.context = context


class NotFoundError(DomainError):
    http_status = status.HTTP_404_NOT_FOUND
    error_code = "NOT_FOUND"


class ValidationFailedError(DomainError):
    http_status = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "VALIDATION_FAILED"


class PermissionDeniedError(DomainError):
    http_status = status.HTTP_403_FORBIDDEN
    error_code = "PERMISSION_DENIED"


class ConflictError(DomainError):
    http_status = status.HTTP_409_CONFLICT
    error_code = "CONFLICT"


class UnauthorizedError(DomainError):
    http_status = status.HTTP_401_UNAUTHORIZED
    error_code = "UNAUTHORIZED"


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "error_code": exc.error_code,
                "message": exc.message,
                "context": exc.context,
                "path": str(request.url.path),
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # Never leak internals (stack traces, query text) to the client.
        # Full detail goes to structured logs only.
        from app.core.logging_config import get_logger

        get_logger("unhandled_exception").error(
            "unhandled_exception", path=str(request.url.path), error=str(exc)
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error_code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected error occurred.",
                "path": str(request.url.path),
            },
        )

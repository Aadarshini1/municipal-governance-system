"""
app/main.py

Application entrypoint. Responsibilities kept intentionally narrow:
create the FastAPI app, wire middleware/exception handlers, mount routers.
No business logic and no route handlers live in this file.

Run locally: uvicorn app.main:app --reload
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging_config import configure_logging, get_logger

# Domain module routers — each new module (Auth, Complaint, GIS, ...) adds
# one import + one include_router line here and nowhere else.
from app.modules.departments.router import router as departments_router
from app.modules.auth.router import router as auth_router
from app.modules.complaints.router import router as complaints_router
from app.modules.admin.router import router as admin_router
from app.modules.notifications.router import router as notifications_router
from app.modules.assignments.router import router as assignments_router
from app.modules.analytics.router import router as analytics_router
from app.modules.reports.router import router as reports_router

settings = get_settings()
configure_logging()
logger = get_logger("app.main")

limiter = Limiter(key_func=get_remote_address, default_limits=[settings.rate_limit_default])

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)

app.include_router(departments_router, prefix=settings.api_v1_prefix)
app.include_router(auth_router, prefix=settings.api_v1_prefix)
app.include_router(complaints_router, prefix=settings.api_v1_prefix)
app.include_router(admin_router, prefix=settings.api_v1_prefix)
app.include_router(notifications_router, prefix=settings.api_v1_prefix)
app.include_router(assignments_router, prefix=settings.api_v1_prefix)
app.include_router(analytics_router, prefix=settings.api_v1_prefix)
app.include_router(reports_router, prefix=settings.api_v1_prefix)


@app.get("/health", tags=["System"])
async def health_check():
    """Liveness/readiness probe target for Docker/Nginx/orchestrator health checks."""
    return {"status": "ok", "environment": settings.environment}


@app.on_event("startup")
async def on_startup():
    logger.info("app_startup", environment=settings.environment)

"""
app/modules/gis/instance.py

Process-wide singleton for WardDetectionService (Module 5) — the whole
point of its in-process STRtree cache is to be shared across requests, so
it must not be reconstructed per-request the way repositories/services
normally are in this codebase's DI pattern.
"""

from functools import lru_cache

from app.core.database import get_sync_engine
from gis_module.ward_detection_service import WardDetectionService


@lru_cache
def get_ward_detection_service() -> WardDetectionService:
    return WardDetectionService(get_sync_engine())

"""
gis_module/ward_detection_service.py

Resolves which ward a given GPS point belongs to.

Design intent (see Module 5 doc, section 3):
- PostGIS ST_Contains is the source of truth.
- A small in-process spatial index cache avoids a DB round-trip on the hot path
  (every complaint submission), refreshed on a TTL since boundaries change rarely.
- Points outside all known boundaries are NOT dropped or forced into a nearest
  match silently — they're routed to a manual-assignment queue.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Optional

from shapely.geometry import Point
from shapely.strtree import STRtree
from sqlalchemy import text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

# How close (in degrees, ~roughly) a point may be to a boundary edge to still
# count as "inside" for the near-line-edge fallback case. ~5m at mid-latitudes.
EDGE_TOLERANCE_DEGREES = 0.00005

# How long the in-process boundary cache is trusted before refreshing from PostGIS.
CACHE_TTL_SECONDS = 15 * 60


@dataclass
class WardDetectionResult:
    ward_id: Optional[int]
    matched_exactly: bool
    used_edge_tolerance: bool
    ambiguous_candidates: list[int]


class WardBoundaryCache:
    """In-process spatial index over active ward boundaries.

    Rebuilt from PostGIS every CACHE_TTL_SECONDS. PostGIS itself remains
    queryable directly (used by boundary_importer's overlap checks and as a
    fallback if the cache is empty/stale on cold start).
    """

    def __init__(self, engine: Engine):
        self._engine = engine
        self._tree: Optional[STRtree] = None
        self._geometries: list = []
        self._ward_ids: list[int] = []
        self._loaded_at: float = 0.0

    def _needs_refresh(self) -> bool:
        return self._tree is None or (time.monotonic() - self._loaded_at) > CACHE_TTL_SECONDS

    def _refresh(self) -> None:
        from shapely import wkb

        with self._engine.connect() as conn:
            rows = conn.execute(
                text(
                    """
                    SELECT ward_id, ST_AsBinary(geom) AS geom_wkb
                    FROM ward_boundaries
                    WHERE deleted_at IS NULL
                    """
                )
            ).fetchall()

        geometries = []
        ward_ids = []
        for ward_id, geom_wkb in rows:
            geometries.append(wkb.loads(bytes(geom_wkb)))
            ward_ids.append(ward_id)

        self._geometries = geometries
        self._ward_ids = ward_ids
        self._tree = STRtree(geometries) if geometries else None
        self._loaded_at = time.monotonic()
        logger.info("Ward boundary cache refreshed: %d active boundaries loaded.", len(geometries))

    def get(self) -> tuple[STRtree | None, list, list[int]]:
        if self._needs_refresh():
            self._refresh()
        return self._tree, self._geometries, self._ward_ids


class WardDetectionService:
    def __init__(self, engine: Engine):
        self._engine = engine
        self._cache = WardBoundaryCache(engine)

    def detect_ward(self, latitude: float, longitude: float) -> WardDetectionResult:
        point = Point(longitude, latitude)  # note: shapely is (x=lon, y=lat)

        tree, geometries, ward_ids = self._cache.get()
        if tree is None:
            logger.warning("No active ward boundaries loaded — cannot resolve ward.")
            return WardDetectionResult(None, False, False, [])

        candidate_idxs = tree.query(point)

        exact_matches = [
            idx for idx in candidate_idxs if geometries[idx].contains(point)
        ]

        if len(exact_matches) == 1:
            return WardDetectionResult(ward_ids[exact_matches[0]], True, False, [])

        if len(exact_matches) > 1:
            # Overlapping active boundaries (mid-redistricting) — most recently
            # imported wins; log ambiguity for admin review rather than guessing silently.
            matched_ward_ids = [ward_ids[i] for i in exact_matches]
            logger.warning(
                "Point (%s, %s) matched multiple active ward boundaries: %s. "
                "Using DB order (most recent import) as tiebreaker.",
                latitude, longitude, matched_ward_ids,
            )
            chosen = self._resolve_most_recent(matched_ward_ids)
            return WardDetectionResult(chosen, True, False, matched_ward_ids)

        # No exact containment — try edge tolerance (point likely on a boundary line)
        near_matches = [
            idx for idx in candidate_idxs
            if geometries[idx].distance(point) <= EDGE_TOLERANCE_DEGREES
        ]
        if near_matches:
            return WardDetectionResult(ward_ids[near_matches[0]], False, True, [])

        # Genuinely outside all known boundaries — do not guess. Caller routes
        # this complaint to a manual-assignment admin queue.
        logger.info("Point (%s, %s) fell outside all known ward boundaries.", latitude, longitude)
        return WardDetectionResult(None, False, False, [])

    def _resolve_most_recent(self, candidate_ward_ids: list[int]) -> int:
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT ward_id
                    FROM ward_boundaries
                    WHERE ward_id = ANY(:ward_ids) AND deleted_at IS NULL
                    ORDER BY imported_at DESC
                    LIMIT 1
                    """
                ),
                {"ward_ids": candidate_ward_ids},
            ).fetchone()
        return row[0] if row else candidate_ward_ids[0]

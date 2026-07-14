"""
gis_module/boundary_importer.py

Imports ward boundary geometries (GeoJSON or KML) into the ward_boundaries table.

Design intent (see Module 5 doc, section 2):
- Strict validation, no silent geometry repair.
- Overlaps with existing active boundaries are flagged, not auto-rejected.
- Previous boundary for a ward is soft-deleted, never hard-deleted.

This module has no framework dependency (no FastAPI import here) so it can be
run as a one-off admin script OR called from the Admin module's upload endpoint.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from shapely.geometry import shape, mapping
from shapely.validation import explain_validity
from sqlalchemy import text
from sqlalchemy.engine import Connection

logger = logging.getLogger(__name__)


class BoundaryValidationError(Exception):
    """Raised when an incoming boundary fails validation. Never auto-fixed."""


@dataclass
class BoundaryImportResult:
    ward_id: int
    boundary_id: int
    had_overlap_warning: bool
    overlapping_ward_ids: list[int]


def _load_geometry(file_path: Path) -> dict:
    """Parse a GeoJSON or KML file into a single GeoJSON geometry dict.

    KML is converted via fastkml/shapely rather than hand-parsed XML, to avoid
    reimplementing coordinate-order and CRS edge cases KML tooling already handles.
    """
    suffix = file_path.suffix.lower()

    if suffix == ".geojson" or suffix == ".json":
        raw = json.loads(file_path.read_text())
        # Accept either a bare geometry, a Feature, or a FeatureCollection with one feature
        if raw.get("type") == "FeatureCollection":
            features = raw["features"]
            if len(features) != 1:
                raise BoundaryValidationError(
                    f"Expected exactly one feature per ward boundary file, got {len(features)}. "
                    "Split multi-ward files before import."
                )
            geometry = features[0]["geometry"]
        elif raw.get("type") == "Feature":
            geometry = raw["geometry"]
        else:
            geometry = raw
        return geometry

    if suffix == ".kml":
        from fastkml import kml

        k = kml.KML()
        k.from_string(file_path.read_bytes())
        # Walk the KML document tree for the first Placemark geometry
        geometry_shape = _first_kml_geometry(k)
        if geometry_shape is None:
            raise BoundaryValidationError("No polygon geometry found in KML file.")
        return mapping(geometry_shape)

    raise BoundaryValidationError(f"Unsupported file type: {suffix}. Use .geojson or .kml.")


def _first_kml_geometry(k):
    for document in k.features():
        for placemark in document.features():
            if getattr(placemark, "geometry", None) is not None:
                return placemark.geometry
    return None


def _validate_geometry(geojson_geom: dict) -> "shapely.geometry.base.BaseGeometry":
    geom = shape(geojson_geom)

    if geom.geom_type not in ("Polygon", "MultiPolygon"):
        raise BoundaryValidationError(
            f"Ward boundary must be Polygon or MultiPolygon, got {geom.geom_type}."
        )

    if not geom.is_valid:
        reason = explain_validity(geom)
        raise BoundaryValidationError(
            f"Invalid geometry rejected (not auto-repaired): {reason}. "
            "Fix the source file and re-upload."
        )

    if geom.area == 0:
        raise BoundaryValidationError("Boundary has zero area — likely a degenerate polygon.")

    return geom


def import_ward_boundary(
    conn: Connection,
    *,
    ward_id: int,
    file_path: Path,
    imported_by_user_id: str,
) -> BoundaryImportResult:
    """
    Validate and load a single ward's boundary file, superseding any prior
    active boundary for that ward (soft-deleted, not removed).

    Caller is responsible for the surrounding transaction — this function
    issues statements but does not commit, so it composes with an outer
    admin-endpoint transaction.
    """
    raw_geometry = _load_geometry(file_path)
    geom = _validate_geometry(raw_geometry)

    # Normalize to MultiPolygon (schema column type) even if source is a single Polygon
    if geom.geom_type == "Polygon":
        from shapely.geometry import MultiPolygon
        geom = MultiPolygon([geom])

    wkt = geom.wkt

    overlap_rows = conn.execute(
        text(
            """
            SELECT ward_id
            FROM ward_boundaries
            WHERE deleted_at IS NULL
              AND ward_id != :ward_id
              AND ST_Overlaps(geom, ST_GeomFromText(:wkt, 4326))
            """
        ),
        {"ward_id": ward_id, "wkt": wkt},
    ).fetchall()
    overlapping_ward_ids = [row[0] for row in overlap_rows]

    if overlapping_ward_ids:
        logger.warning(
            "Ward %s boundary overlaps existing wards %s — flagged for admin review, not blocked.",
            ward_id,
            overlapping_ward_ids,
        )

    # Supersede previous active boundary for this ward (soft delete, keep history)
    conn.execute(
        text(
            """
            UPDATE ward_boundaries
            SET deleted_at = now()
            WHERE ward_id = :ward_id AND deleted_at IS NULL
            """
        ),
        {"ward_id": ward_id},
    )

    source_format = "KML" if file_path.suffix.lower() == ".kml" else "GEOJSON"

    result_row = conn.execute(
        text(
            """
            INSERT INTO ward_boundaries (ward_id, geom, source_format, source_file, imported_at)
            VALUES (:ward_id, ST_GeomFromText(:wkt, 4326), :source_format, :source_file, now())
            RETURNING id
            """
        ),
        {
            "ward_id": ward_id,
            "wkt": wkt,
            "source_format": source_format,
            "source_file": str(file_path.name),
        },
    ).fetchone()
    boundary_id = result_row[0]

    conn.execute(
        text(
            """
            INSERT INTO audit_logs (user_id, action, entity_type, entity_id, new_value)
            VALUES (:user_id, 'WARD_BOUNDARY_IMPORTED', 'ward_boundaries', :boundary_id, :new_value)
            """
        ),
        {
            "user_id": imported_by_user_id,
            "boundary_id": str(boundary_id),
            "new_value": json.dumps(
                {"ward_id": ward_id, "overlaps": overlapping_ward_ids, "source": str(file_path.name)}
            ),
        },
    )

    return BoundaryImportResult(
        ward_id=ward_id,
        boundary_id=boundary_id,
        had_overlap_warning=bool(overlapping_ward_ids),
        overlapping_ward_ids=overlapping_ward_ids,
    )

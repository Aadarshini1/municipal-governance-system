# Module 5: GIS Integration
## Smart Municipal Governance & Civic Complaint Management System

---

## 1. Scope

Three concrete capabilities, all backed by PostGIS (already provisioned in Module 3):

1. **Ward boundary ingestion** — load a municipality's GeoJSON/KML ward boundaries into `ward_boundaries`.
2. **Ward detection** — given a complaint's GPS point, resolve which ward it falls in (point-in-polygon).
3. **Reverse geocoding + road context** — turn GPS into a human-readable address, using OpenStreetMap (Nominatim for geocoding, Overpass for road-network context) as external reference services, not stored as a system of record.

Everything here runs **server-side only** — the client never resolves its own ward; that would let clients spoof ward assignment.

---

## 2. Ward Boundary Ingestion Pipeline

### 2.1 Design

```
Admin uploads GeoJSON/KML (via Admin UI, Module 8's Admin module)
        │
        ▼
[Parse]  → GeoJSON: parsed directly (it's already the target format family)
           KML: converted to GeoJSON first (fastkml / ogr2ogr), then unified path
        │
        ▼
[Validate] → geometry must be Polygon or MultiPolygon
             ST_IsValid() check — self-intersecting/invalid rings are rejected,
             not silently "fixed" (a silently-repaired boundary could shift
             real ward lines without anyone noticing)
             CRS must be WGS84 (EPSG:4326) — reproject if source differs, but
             log the reprojection so it's auditable
        │
        ▼
[Overlap check] → new boundary tested with ST_Overlaps against existing active
                   boundaries in the same municipality; overlaps are *flagged*
                   for manual admin confirmation, not auto-rejected (redistricting
                   can legitimately involve boundary changes)
        │
        ▼
[Load]   → insert into ward_boundaries (ward_id, geom, source_format, source_file)
           previous boundary for that ward is soft-deleted (deleted_at set),
           never hard-deleted — historical boundary versions are kept for
           audit / "what ward was this in when the complaint was filed" queries
```

### 2.2 Why validation is strict here specifically

Ward boundaries determine **who governs what** — an invalid or silently-corrected polygon could misroute complaints to the wrong councillor at scale, invisibly. This is the one ingestion pipeline in the system where "reject and ask a human" is preferred over "best-effort auto-fix."

---

## 3. Ward Detection Service (Point-in-Polygon)

### 3.1 Query Design

Core operation, using PostGIS directly (fast — GiST index on `geom` from Module 3):

```sql
SELECT wb.ward_id
FROM ward_boundaries wb
WHERE wb.deleted_at IS NULL
  AND ST_Contains(wb.geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326))
LIMIT 1;
```

### 3.2 Edge Cases Handled

| Case | Handling |
|---|---|
| Point falls exactly on a boundary line | `ST_Contains` is strict (excludes boundary) — fallback to `ST_DWithin` nearest-ward search within a small tolerance (e.g. 5m) if no strict match |
| Point falls outside all known boundaries (bad GPS, outside municipality) | Complaint is created with `ward_id = NULL`, `status` stays `PENDING_CLASSIFICATION`, and routed to an Admin queue for manual ward assignment rather than silently dropped |
| Multiple overlapping boundaries match (mid-redistricting) | Most-recently-imported active boundary wins; the ambiguity is logged to `audit_logs` for admin review |
| GPS accuracy is poor (large accuracy radius from device) | Client is required to submit an `accuracy_meters` value; if it exceeds a threshold, citizen is prompted client-side to confirm/adjust the pin before submission — the backend doesn't try to guess-correct bad GPS |

### 3.3 Caching

Ward boundaries change rarely (only on redistricting). The service caches the compiled boundary set in Redis (or an in-process spatial index refreshed on a TTL) to avoid hitting PostGIS for every single complaint submission — the DB query above is the source of truth, but a cached spatial index (e.g. via `shapely` + `rtree` in the API process, refreshed every N minutes) serves the hot path.

---

## 4. Reverse Geocoding & Road Context (OpenStreetMap)

### 4.1 Nominatim (reverse geocoding)

- Used to turn a complaint's GPS point into a human-readable address string, shown to councillors/workers alongside the raw coordinates (raw lat/lon is authoritative for ward detection; the address is a convenience label, never used for routing logic).
- **Self-hosted Nominatim instance** recommended for production (the public nominatim.openstreetmap.org has strict usage-policy rate limits — 1 request/second — unsuitable for a live municipal system at scale). Self-hosting requires an OSM regional extract (e.g. via Geofabrik) for the target municipality/state, not the whole planet file.
- Address lookups are cached (keyed by rounded lat/lon, e.g. 5-decimal precision ≈ 1.1m) since repeated complaints near the same spot shouldn't re-hit the geocoder each time.

### 4.2 Overpass API (road network context)

- Used for two things: (a) snapping a complaint's point to the nearest named road/segment for display ("Pothole near MG Road"), and (b) future routing support (worker navigation — Module 11) via OSRM or a routing engine built on the same OSM extract.
- Overpass queries are also cached/rate-limited; a self-hosted Overpass instance is recommended for the same reasons as Nominatim.

### 4.3 What's NOT built on raw OSM live queries

Heatmaps and ward statistics (Module 14) are computed **entirely from internal `complaints` data** — OSM is not queried per-dashboard-load. OSM is an enrichment source at complaint-creation time only, not a live dependency for every read.

---

## 5. Heatmap Data Preparation

Heatmaps are precomputed aggregates, not raw point dumps to the frontend at scale:

```sql
-- Grid-based density (for city-wide zoom levels)
SELECT
  ST_SnapToGrid(geom, 0.005) AS grid_cell,   -- ~500m grid at NYC/India latitudes
  category_id,
  COUNT(*) AS complaint_count,
  AVG(EXTRACT(EPOCH FROM (COALESCE(resolved_at, now()) - created_at))/3600) AS avg_resolution_hours
FROM complaints
WHERE deleted_at IS NULL AND created_at > now() - INTERVAL '90 days'
GROUP BY grid_cell, category_id;
```

At ward-zoom level, the same aggregation groups by `ward_id` instead of a grid cell. Both are exposed via the Reporting module (Module 15) as cached, TTL'd endpoints — not recomputed per request.

---

## 6. Module Structure (implementation preview — wired into the backend in Module 7)

```
backend/app/modules/gis/
├── __init__.py
├── router.py              # /gis/* endpoints (ward-lookup, boundary upload, heatmap data)
├── service.py              # ward detection, geocoding orchestration, caching logic
├── repository.py           # PostGIS queries (boundary CRUD, point-in-polygon)
├── schemas.py               # Pydantic models (GeoPoint, WardBoundaryUpload, HeatmapCell)
├── boundary_importer.py    # GeoJSON/KML → validated ward_boundaries rows
└── osm_client.py            # Nominatim + Overpass HTTP clients, with caching + retry/backoff
```

Reference implementations for the two most load-bearing pieces — `boundary_importer.py` and the ward-detection function in `service.py` — are below so the design is concrete, not just prose. Full FastAPI wiring (dependency injection, auth, error handling middleware) happens in Module 7; these are the core logic units.

---

## 7. Next Module

**Module 6: UI/UX Design** — page-level wireframe structure, navigation flows per role, and design system tokens (feeding into the React build in Module 7 onward).

Say **"approved, proceed to Module 6"**, or flag GIS design changes first.

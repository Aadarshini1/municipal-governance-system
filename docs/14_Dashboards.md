# Module 14: Dashboards

Backing data for the dashboard pages from Module 6 (UI/UX Design).

## What was built
`app/modules/analytics/router.py`:
- `GET /analytics/ward/{ward_id}/summary` — status counts + avg resolution hours (Ward Dashboard).
- `GET /analytics/trends` — daily complaint volume, optionally ward-scoped (Complaint Trends chart).
- `GET /analytics/categories/breakdown` — counts by category (Complaint Categories chart).
- `GET /analytics/heatmap` — grid-based density query, directly implementing the SQL designed in Module 5, section 5.
- `GET /analytics/commissioner/city-wide` — top-level counts for the Commissioner's landing dashboard.

## Key decisions
- **Queries run live against `complaints`, uncached**, per Module 2's infra rationale (no separate data-warehouse/ETL layer at this deployment scale). Every query is a reasonable Redis TTL-cache candidate if load becomes an issue — deliberately left uncached here so the reference implementation reports real, verifiable numbers during development rather than a caching layer that could mask a query bug.
- **Every analytics endpoint is role-gated** (`COUNCILLOR`/`COMMISSIONER`/`ADMIN`, with heatmap and city-wide restricted further to `COMMISSIONER`/`ADMIN`) — a citizen cannot query ward-wide or city-wide aggregates, only their own complaint history (Module 9's `/complaints/me`).

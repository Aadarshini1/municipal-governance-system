# Module 3: Database Design
## Smart Municipal Governance & Civic Complaint Management System

Engine: **PostgreSQL 15+** with **PostGIS** extension (geospatial columns for ward boundaries and complaint locations).

Companion file: `schema.sql` — full executable DDL for everything below.

---

## 1. Design Principles Applied

- **3NF normalization** throughout; no repeating groups, no derived columns stored except cached aggregates explicitly marked as such (e.g. councillor average rating, refreshed by trigger/job, not hand-maintained).
- **Every table** has: surrogate `id BIGSERIAL/UUID` PK, `created_at`, `updated_at` (auto-maintained via trigger), `deleted_at` (soft delete — `NULL` = active).
- **No hard deletes** anywhere in the domain schema — `deleted_at IS NULL` is the "active" filter, enforced via partial indexes and app-layer default scopes.
- **Foreign keys** are `ON DELETE RESTRICT` by default (protect referential integrity); a few lifecycle tables (status history, audit logs) use `ON DELETE CASCADE` intentionally since they're pure children of their parent.
- **ENUM types** used for closed, small value sets (status, priority, channel) instead of free-text, to keep the DB itself a source of truth for valid states.
- **Geospatial columns** (`GEOMETRY(Point, 4326)` for complaint location, `GEOMETRY(MultiPolygon, 4326)` for ward boundaries) with **GiST indexes** for fast point-in-polygon and proximity queries.
- **Indexes**: every FK column indexed; additional composite indexes on hot query paths (`complaints(ward_id, status)`, `complaints(status, sla_due_at)` for the escalation sweep, `notifications(user_id, read_at)`).

---

## 2. Entity List (24 tables)

**Identity & Access**: `roles`, `permissions`, `role_permissions`, `users`, `refresh_tokens`, `otp_verifications`

**People (role profiles)**: `citizens`, `councillors`, `workers`

**Org structure**: `departments`, `wards`, `ward_boundaries`

**Complaint domain**: `complaint_categories`, `complaints`, `complaint_images`, `complaint_videos`, `complaint_status_history`, `complaint_duplicates`

**Workflow**: `assignments`, `ratings`, `reviews`, `notifications`, `escalations`, `sla_configurations`

**Governance**: `audit_logs`

---

## 3. ER Diagram (Mermaid)

```mermaid
erDiagram
    ROLES ||--o{ USERS : "has"
    ROLES ||--o{ ROLE_PERMISSIONS : "grants"
    PERMISSIONS ||--o{ ROLE_PERMISSIONS : "granted via"

    USERS ||--o| CITIZENS : "profile"
    USERS ||--o| COUNCILLORS : "profile"
    USERS ||--o| WORKERS : "profile"
    USERS ||--o{ REFRESH_TOKENS : "owns"
    USERS ||--o{ NOTIFICATIONS : "receives"
    USERS ||--o{ AUDIT_LOGS : "performs"

    DEPARTMENTS ||--o{ WORKERS : "employs"
    DEPARTMENTS ||--o{ COMPLAINT_CATEGORIES : "handles"

    WARDS ||--o{ WARD_BOUNDARIES : "has geometry"
    WARDS ||--o| COUNCILLORS : "represented by"
    WARDS ||--o{ COMPLAINTS : "located in"

    COMPLAINT_CATEGORIES ||--o{ COMPLAINTS : "classifies"
    COMPLAINT_CATEGORIES ||--o{ SLA_CONFIGURATIONS : "configures"

    CITIZENS ||--o{ COMPLAINTS : "files"
    COMPLAINTS ||--o{ COMPLAINT_IMAGES : "has"
    COMPLAINTS ||--o{ COMPLAINT_VIDEOS : "has"
    COMPLAINTS ||--o{ COMPLAINT_STATUS_HISTORY : "tracks"
    COMPLAINTS ||--o{ COMPLAINT_DUPLICATES : "flags"
    COMPLAINTS ||--o| ASSIGNMENTS : "assigned via"
    COMPLAINTS ||--o| RATINGS : "rated via"
    COMPLAINTS ||--o{ ESCALATIONS : "may escalate"
    COMPLAINTS ||--o{ OTP_VERIFICATIONS : "verified via"

    WORKERS ||--o{ ASSIGNMENTS : "performs"
    RATINGS ||--o| REVIEWS : "elaborated by"
```

---

## 4. Table-by-Table Notes (selected — full DDL in schema.sql)

### `users`
Central identity table. `role_id` FK to `roles`; a user's *profile* (citizen/councillor/worker) lives in a separate 1:0..1 table so role-specific attributes don't pollute the core identity table. Password stored as `password_hash` (bcrypt/argon2) — never plaintext, never reversible.

### `wards` + `ward_boundaries`
Split deliberately: `wards` holds business attributes (name, code, councillor), `ward_boundaries` holds the geometry + metadata about its source file (GeoJSON/KML import). This separation allows re-importing/correcting geometry without touching ward business data, and supports versioned boundaries later (e.g. redistricting) without a schema change.

### `complaints`
The core transactional table. Stores both raw `latitude`/`longitude` (human-readable, always present) and a derived `geom GEOMETRY(Point,4326)` (for spatial joins) kept in sync via trigger. `ward_id` is resolved server-side via point-in-polygon against `ward_boundaries` at creation time — never trusted from client input. `status` is an ENUM (`PENDING_CLASSIFICATION, OPEN, ASSIGNED, IN_PROGRESS, PENDING_APPROVAL, RESOLVED, CLOSED, ESCALATED, REOPENED`). `sla_due_at` is computed at creation from `sla_configurations` and checked by the escalation sweep job.

### `complaint_status_history`
Append-only audit trail of every status transition — never updated, only inserted. This is what powers the citizen-facing "live tracking" timeline.

### `complaint_duplicates`
Supports the AI duplicate-detection feature: links a new complaint to a suspected existing one with a confidence score, without merging/deleting either — a human (councillor) confirms before any merge action.

### `assignments`
One active assignment per complaint at a time (enforced via partial unique index on `complaint_id WHERE deleted_at IS NULL AND status != 'REASSIGNED'`), but history is preserved (soft-deleted/superseded rows stay, not overwritten) so reassignment history is auditable.

### `ratings` + `reviews`
Split so a rating (numeric, structured) can exist without a review (free text), and so review moderation/edit-history could later be added to `reviews` without touching the numeric rating record.

### `otp_verifications`
Stores only a hashed OTP (never plaintext) with `expires_at` and `verified_at`. Generic `purpose` enum (`WORKER_ARRIVAL`, future purposes) so it's reusable beyond just worker-arrival verification.

### `sla_configurations`
Per `(category_id, priority)` pair: `sla_hours` (when it's "due") and `escalation_hours` (grace before auto-escalation fires). Configurable by Admin — not hardcoded — since SLA policy is a municipal governance decision, not a code constant.

### `audit_logs`
Generic `entity_type` + `entity_id` + `old_value`/`new_value` (JSONB) pattern — one audit table covers every entity in the system rather than per-table audit tables, keeping the audit surface centrally queryable.

---

## 5. Normalization Rationale

- **1NF**: all columns atomic (e.g. no comma-separated category lists — `complaint_categories` is its own table; multi-image support via `complaint_images` child table, not an array column).
- **2NF/3NF**: role-specific attributes (councillor's ward, worker's department) live on the profile tables, not on `users`, since they depend on the *role*, not the *user identity* itself. Cached aggregates (e.g. `councillors.avg_rating`) are the one intentional denormalization, justified by dashboard read frequency vs. write frequency, and kept consistent via a scheduled recompute job (documented as such in code, never silently drifting).

---

## 6. Indexing Strategy Summary

| Table | Index | Reason |
|---|---|---|
| `complaints` | `(ward_id, status)` | Councillor dashboard filter |
| `complaints` | `(status, sla_due_at)` | Escalation sweep query |
| `complaints` | GiST on `geom` | Heatmaps, proximity |
| `complaints` | `(citizen_id, created_at DESC)` | Citizen complaint history |
| `ward_boundaries` | GiST on `geom` | Point-in-polygon ward detection |
| `notifications` | `(user_id, read_at)` | Unread notification count |
| `audit_logs` | `(entity_type, entity_id)` | Entity audit trail lookup |
| `assignments` | partial unique `(complaint_id) WHERE status='ACTIVE'` | One active assignment rule |
| all tables | partial index `WHERE deleted_at IS NULL` | Soft-delete-aware queries |

---

## 7. Next Module

**Module 4: Dataset Analysis & Integration** — mapping NYC 311 fields into this schema (ETL plan), and the AI dataset preprocessing plan (Road Issues, Urban Issues, RAD) for model training.

Say **"approved, proceed to Module 4"**, or request schema changes first.

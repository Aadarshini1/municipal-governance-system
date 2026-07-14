# Module 9: Complaint Module

Core domain module: complaint submission, the citizen-profile creation deferred from Module 8, status lifecycle, image storage, and wiring of the GIS (Module 5) and AI (Module 13's client-side interface) pipelines into one working submission flow.

## What was built
- `app/core/object_storage.py` — S3/MinIO wrapper; images are stored under `entity/entity_id/uuid.ext` keys and served via short-lived presigned URLs, never a public bucket.
- `app/modules/citizens/models.py` — `Citizen` ORM + `CitizenService.get_or_create_profile`, fulfilling Module 8's deferral: a profile is created lazily on first complaint submission rather than as a separate onboarding step.
- `app/modules/complaints/{models,schemas,repository,service,router,sla,ai_client}.py` — full submission → classification → ward-resolution → SLA-computation → storage pipeline, plus the status-transition state machine.
- `gis_module/` copied into the backend package so `WardDetectionService` (Module 5) is actually importable and wired via a process-wide singleton (`app/modules/gis/instance.py`) rather than reconstructed per-request — its whole value is the shared in-process spatial cache.

## Key decisions
- **Ward is always resolved server-side from GPS**, never trusted from client input — consistent with Module 5's design.
- **AI classification degrades gracefully.** If the AI service is slow/unreachable, `ai_client.py` catches the failure and returns a MEDIUM-priority, no-category-hint result rather than blocking submission. A citizen should never be unable to file a complaint because a model server hiccupped.
- **`category_id` is deliberately left `NULL` at submission time.** The AI service returns a category *name hint* (e.g. `"pothole"`), not a foreign key — resolving that to an actual `complaint_categories.id` needs the Admin-managed category table (Module 10) and is left for a human (citizen/councillor) to confirm via a follow-up PATCH, rather than silently guessing a wrong FK.
- **GPS-outside-all-wards case**: complaint is created with `status = PENDING_CLASSIFICATION` and `ward_id = NULL`, filterable as a manual-assignment admin queue — matches Module 5's documented edge case handling, not silently dropped or force-matched.
- **Status transitions are a strict graph** (`ALLOWED_TRANSITIONS` in `service.py`), matching Module 1's lifecycle exactly — e.g. `OPEN` cannot jump straight to `RESOLVED`. Fully unit-tested in Module 16.
- **Known sync/async seam, flagged not hidden**: `WardDetectionService` uses a synchronous SQLAlchemy engine (`get_sync_engine()` in `core/database.py`), a carryover from Module 5 predating the backend's async standardization. Documented as a hardening item for Module 17, not silently patched over.

## Test coverage
Status-transition logic is exhaustively tested in `tests/test_complaint_transitions.py` (Module 16) — every non-terminal status has at least one outgoing edge, terminal states reject all transitions, and skipping the pipeline (e.g. OPEN → RESOLVED directly) is rejected.

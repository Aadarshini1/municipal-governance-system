# Module 10: Ward Routing (finalized) & Admin Module

Finalizes the auto-routing promise from Module 1's lifecycle ("complaint automatically reaches responsible councillor") and delivers the Admin surface: ward/category/user management and boundary upload.

## What was built
- `app/modules/admin/models.py` — `Ward`, `ComplaintCategory`, `Councillor` ORM models.
- `app/modules/admin/router.py` — ward CRUD, ward boundary upload (delegates to Module 5's `boundary_importer.import_ward_boundary` — validation/overlap-flagging logic is reused, not reimplemented), category CRUD, user status management (activate/suspend), all gated by `require_permission` (Module 8) rather than raw role checks, since these are exactly the capabilities the permission-code layer was built for.
- **Councillor auto-notification wired into `ComplaintService.submit_complaint`**: when a complaint reaches `OPEN` status, the assigned ward's councillor is looked up via `CouncillorRepository.get_by_ward_id` and notified through the Notification module (built alongside this module, out of strict numeric order, since ward routing's "reaches the councillor" promise needed it to be real rather than a stub).

## Key decisions
- **Boundary upload is a thin transport wrapper.** All the actual validation/overlap-detection logic lives in Module 5's `boundary_importer.py` — this module doesn't duplicate it, just adapts the sync-`Connection`-based function to an async FastAPI upload endpoint (via the same `get_sync_engine()` seam noted in Module 9).
- **Both `councillor_repository` and `notification_service` are optional dependencies on `ComplaintService`** (`None`-checked before use) — the complaint submission flow still works in isolation (unit tests, or a deployment that hasn't wired notifications yet) rather than hard-requiring modules built later in the sequence.
- **User status changes take effect immediately**, not on next token expiry — `get_current_user` (Module 8) does a real DB lookup every request, so a `SUSPENDED` status set here blocks the very next API call from that user.

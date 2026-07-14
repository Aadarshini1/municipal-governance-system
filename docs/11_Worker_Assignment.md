# Module 11: Worker Assignment

The assign → verify → resolve workflow from Module 1's lifecycle, end to end.

## What was built
- `app/modules/assignments/{models,repository,service,router}.py` — `Worker`/`Assignment` ORM, one-active-assignment-per-complaint enforcement, the full worker job flow.
- `app/modules/assignments/otp.py` — worker-arrival OTP using the **original** Module 3 `otp_verifications` shape (`citizen_id` + `complaint_id`), distinct from Module 8's auth OTPs which use the migration-0002 `user_id` column. This is the use case that table was originally designed for.

## Workflow implemented
1. **Councillor assigns a worker** (`POST /assignments`) — rejects if an active assignment already exists (`ConflictError`, matching schema.sql's partial unique index intent); sets worker `availability_status = BUSY`; transitions complaint to `ASSIGNED`.
2. **Worker triggers arrival OTP** on-site — generates and stores a hashed OTP, dispatches it to the citizen via the Notification module (SMS channel).
3. **Worker verifies the citizen-shared OTP** — same expiry/attempt-lockout pattern as Module 8's auth OTPs (10 min, 5 attempts), reusing `verify_otp_code` from `core/security.py`.
4. **Worker uploads before-photo** → complaint transitions to `IN_PROGRESS`.
5. **Worker uploads after-photo** → complaint transitions to `PENDING_APPROVAL`.
6. **Councillor approves** → `RESOLVED`, assignment marked `COMPLETED`, worker freed back to `AVAILABLE`. **Or rejects** with a reason → bounces back to `IN_PROGRESS` (matches the `PENDING_APPROVAL → IN_PROGRESS` edge in Module 9's transition graph).

## Key decisions
- **Every worker action is scoped to their own active assignment** (`_get_active_assignment_for_worker`) — a worker cannot upload photos or verify OTP for a job that isn't theirs, checked at the service layer, not just via role.
- **Worker availability is a side effect of assignment/completion**, not a manually-toggled field in this flow — `BUSY` on assign, `AVAILABLE` on completion — keeping the councillor's "assign worker" dropdown (Module 6's wireframe) accurate without a separate sync step.

# Module 8: Authentication & RBAC
## Smart Municipal Governance & Civic Complaint Management System

This module replaces Module 7's auth stub with a real implementation: registration, login, refresh-token rotation, logout, OTP-based phone verification and password reset, and two levels of RBAC enforcement (`require_role` for coarse role checks, `require_permission` for fine-grained, code-level checks).

> Same verification caveat as Module 7: no outbound network access in this environment, so dependencies couldn't be `pip install`ed and `pytest` couldn't actually run. All 11 new files (auth module + updated dependencies.py) pass `python -m py_compile`. Please run the test suite yourself before trusting it fully — I've reasoned through the logic carefully, but that's not a substitute for execution.

---

## 1. A Schema Change, Flagged Explicitly

Module 3's `otp_verifications` table was designed around the worker-arrival OTP use case (`complaint_id` + `citizen_id`). Auth needs OTP for phone verification and password reset — flows that happen for a bare `user`, sometimes before any `citizen` profile exists. Rather than silently repurpose `citizen_id` for this or quietly bolt something on, I added:

- **Alembic migration `0002_otp_add_user_id.py`**: adds a nullable `user_id` column + FK + index, plus a check constraint requiring at least one of `user_id`/`citizen_id` to be set.
- **`0001_baseline.py`**: a no-op migration marking where `schema.sql` left off, so `alembic stamp 0001_baseline` gives you a clean starting point for `0002` onward without re-running DDL that `schema.sql` already applied.

This is called out here rather than buried in code comments because it's a real change to an "approved" module — worth knowing about even though it doesn't touch anything else you approved.

---

## 2. What Was Built

| File | Purpose |
|---|---|
| `app/modules/auth/models.py` | ORM for `roles`, `permissions`, `role_permissions`, `users`, `refresh_tokens`, `otp_verifications` |
| `app/modules/auth/schemas.py` | Register/Login/Token/OTP request-response contracts |
| `app/modules/auth/repository.py` | `UserRepository`, `RefreshTokenRepository`, `OtpRepository`, `RBACRepository` |
| `app/modules/auth/service.py` | All business rules — see section 3 |
| `app/modules/auth/router.py` | `/auth/register`, `/login`, `/refresh`, `/logout`, `/otp/request`, `/otp/verify`, `/me` |
| `app/core/dependencies.py` (updated) | Real DB-backed `get_current_user`; new `require_permission(code)` |
| `app/core/security.py` (updated) | Added `generate_otp`, `hash_otp`, `verify_otp_code` |
| `scripts/seed_permissions.py` | Idempotent permission + role-grant seeding, separate from `schema.sql`'s role seed |
| `tests/conftest_auth.py`, `tests/test_auth_service.py` | 6 unit tests against fake repositories |

---

## 3. Key Design Decisions

**Registration is citizen-only.** `/auth/register` always assigns the `CITIZEN` role — there's no role parameter a client can set. Councillor/Worker/Commissioner/Admin accounts are provisioned by an Admin (Module 10's user-management endpoints, gated by `require_permission("user.manage")`). Letting self-registration pick a role would be a privilege-escalation hole.

**Login gives an identical error for "no such user" and "wrong password."** Distinguishing them lets an attacker enumerate which emails/phones have accounts. Both paths raise the same `UnauthorizedError("Invalid credentials.")`.

**Refresh tokens rotate on every use, and reuse is rejected.** Each `/auth/refresh` call revokes the token just used and issues a new pair. If a stolen refresh token is used by an attacker and then the legitimate user's client tries to use its own (now-already-consumed-by-someone-else) token, that reuse attempt fails — a real signal worth logging/alerting on in production (hook point: `AuthService.refresh_access_token`, where the revoked-token lookup already exists — Module 12's Notification module could add a security-alert dispatch there later).

**OTP is hashed with HMAC-SHA256, not bcrypt** — deliberately. Bcrypt's cost factor defends against offline brute-forcing of a leaked hash; a 6-digit OTP's real protection is its 10-minute expiry and 5-attempt lockout, both enforced in `AuthService`. Bcrypt here would add latency with no real security benefit for this specific secret shape. Passwords still use bcrypt (`security.py`'s original `hash_password`/`verify_password`, unchanged).

**Password reset revokes every existing session.** On a successful `PASSWORD_RESET` OTP verification, `AuthService` calls `refresh_repo.revoke_all_for_user` — a leaked password shouldn't leave old refresh tokens usable after the owner resets it.

**Two RBAC layers, on purpose.** `require_role("ADMIN")` is fine when a capability maps cleanly onto one or two role names (used already in Module 7's `departments` router). `require_permission("ward.boundary.upload")` is for anything that might later be granted to a different role, or split across roles, without a code change — `role_permissions` is the actual source of truth, seeded by `scripts/seed_permissions.py` rather than hardcoded into `schema.sql` (since the permission set will keep growing as later modules are built).

---

## 4. What's Deliberately Deferred

- **`citizens` profile row creation** (full name, address, default ward) is not done in `register_citizen` — it's owned by whichever module first needs to read/write those fields, wired in at Module 9 (Complaint module), so Auth doesn't reach into another bounded context's table prematurely.
- **SMS dispatch for OTPs** isn't implemented here — `AuthService._issue_otp` generates and stores the code and returns it to the caller (never logged, never in an API response); actually sending it via SMS is the Notification module's job (Module 12).
- **Account lockout after repeated failed logins** (as opposed to OTP attempt lockout, which is built) is noted but not implemented in this module — worth adding alongside rate limiting hardening, likely in Module 17 (Security/Testing hardening pass) once the full attack surface is visible.

---

## 5. Test Coverage

`test_auth_service.py`: duplicate-registration rejection, login enumeration-safety (identical error for bad user vs. bad password), successful login issuing a distinct token pair, refresh-token rotation + reuse rejection, and the OTP wrong-code lockout after 5 attempts.

---

## 6. Next Module

**Module 9: Complaint Module** — the core domain: complaint submission (photo/GPS/description), the citizen profile creation this module deferred, status transitions, image/video upload orchestration to object storage, and wiring the AI/GIS async pipeline from Modules 4 and 5 into the actual submission flow.

Say **"approved, proceed to Module 9"**, or flag changes first.

# Module 7: Backend Setup
## Smart Municipal Governance & Civic Complaint Management System

This module delivers the **FastAPI project scaffold**: Clean Architecture folder structure, core cross-cutting infrastructure (config, DB, security, logging, exceptions, DI), and one fully working reference module (**Departments**) that demonstrates the router → service → repository → model pattern every subsequent domain module (Auth, Complaint, GIS, Assignment, Notification, Escalation, Reporting, Admin) will follow.

> Note on verification: this environment has no outbound network access, so `pip install` / `pytest` could not be executed live here. Every file was verified with `python -m py_compile` (all pass). Run `pip install -r requirements.txt && pytest` in a networked environment to execute the test suite for real.

---

## 1. Folder Structure

```
backend/
├── app/
│   ├── main.py                      # FastAPI app creation, middleware, router mounting
│   ├── core/                         # Cross-cutting infrastructure, used by every module
│   │   ├── config.py                  # Typed settings (pydantic-settings), reads .env
│   │   ├── database.py                # Async SQLAlchemy engine/session, get_db dependency
│   │   ├── security.py                # Password hashing, JWT encode/decode primitives
│   │   ├── logging_config.py          # Structured (JSON) logging via structlog
│   │   ├── exceptions.py              # Domain exception types + FastAPI exception handlers
│   │   └── dependencies.py            # get_current_user, require_role, shared DI helpers
│   ├── common/                        # Reusable, generic building blocks (no business logic)
│   │   ├── base_repository.py          # Generic CRUD + soft-delete + pagination repository
│   │   ├── base_schema.py              # ORMBaseModel / TimestampedSchema mixins
│   │   └── pagination.py               # PageParams + PagedResponse envelope
│   └── modules/                       # One folder per bounded context (Module 2's boundaries)
│       └── departments/                # Reference implementation — the template to copy
│           ├── models.py                # SQLAlchemy ORM model (mirrors schema.sql exactly)
│           ├── schemas.py               # Pydantic request/response contracts
│           ├── repository.py            # Data access (extends BaseRepository)
│           ├── service.py               # Business rules (what's unit-tested)
│           └── router.py                # HTTP layer only — thin, no logic
├── alembic/
│   ├── env.py                         # Wired to app settings + Base.metadata
│   └── script.py.mako                  # Migration file template
├── alembic.ini
├── tests/
│   ├── conftest.py                    # Fake repository fixtures for fast unit tests
│   └── test_departments.py             # Reference test suite (5 tests, service-layer rules)
├── requirements.txt
├── Dockerfile                          # Multi-stage build, non-root runtime user, healthcheck
├── pytest.ini
└── .env.example                        # Every required config value, documented
```

---

## 2. Why Each Piece Exists

| File | Purpose |
|---|---|
| `core/config.py` | Single source of truth for all environment-dependent values. Nothing else in the codebase reads `os.environ` directly — this is what makes dev/staging/prod behave identically except for `.env` contents. |
| `core/database.py` | One engine per process, one session per request via `get_db`. `pool_pre_ping=True` avoids serving stale connections after a DB restart — a real production failure mode, not a theoretical one. |
| `core/security.py` | Framework-agnostic (no FastAPI imports) so hashing/JWT logic is unit-testable in total isolation. Module 8 builds the full login/refresh flow on top of these primitives. |
| `core/exceptions.py` | Services raise typed `DomainError` subclasses, never raw `HTTPException` — keeps business logic reusable outside an HTTP context (e.g. a background job or CLI script could call the same service). The catch-all handler ensures internals (stack traces, SQL) never leak to a client response. |
| `core/dependencies.py` | Defines `get_current_user`/`require_role` now as a **structural stub** so every module built from here on can already depend on a stable auth interface; Module 8 fills in the real user-lookup and finer-grained permission-code checks. |
| `common/base_repository.py` | Every module's repository gets create/get/list/update/soft-delete for free; only genuinely custom queries (e.g. `get_by_name`) are written per-module. |
| `common/pagination.py` | One pagination shape (`page`, `page_size`, `total_pages`) across all list endpoints — API consumers never encounter three different pagination conventions in one system. |
| `modules/departments/*` | The **reference/template module**. It's deliberately the simplest real entity in the schema (Module 3) — no geometry, no state machine, no async AI calls — so it isolates and demonstrates the *pattern* cleanly before Complaint (Module 9), which is far more complex, reuses it. |
| `alembic/` | Incremental migrations **from** the Module 3 `schema.sql` baseline going forward — schema.sql is the authoritative initial schema; Alembic is for changes after that, not a schema regenerator. |
| `tests/conftest.py` + `test_departments.py` | Demonstrates the **testing philosophy**: service-layer unit tests run against a fake in-memory repository (fast, no DB, isolates business-rule bugs from persistence bugs). Full integration tests against a real Postgres arrive in Module 16. |
| `Dockerfile` | Multi-stage (build deps discarded from final image), runs as non-root `appuser`, has a real `HEALTHCHECK` hitting `/health` — all production-hygiene basics, not deferred to the Deployment module. |

---

## 3. The Pattern Every Future Module Repeats

```
Request → router.py (parse/validate input, call service, serialize output)
              ↓
          service.py (business rules, orchestration, raises DomainError subclasses)
              ↓
          repository.py (extends BaseRepository; only custom queries added)
              ↓
          models.py (SQLAlchemy ORM, mirrors schema.sql)
```

Adding a new module (e.g. Module 9's Complaint module) means: create `app/modules/complaints/{models,schemas,repository,service,router}.py` following this exact shape, then add one import + one `include_router()` line to `main.py`. Nothing else in the scaffold needs to change — this is what "modular monolith, extraction-ready" (Module 2) looks like concretely.

---

## 4. Test Coverage Included

`test_departments.py` covers the service-layer rules: successful creation, duplicate-name rejection, not-found handling, rename-to-duplicate rejection, and soft-delete correctly excluding a row from list results. This is the baseline pattern — every module's service gets an equivalent test file as it's built.

---

## 5. Next Module

**Module 8: Authentication & RBAC** — fills in `get_current_user` for real (DB-backed user lookup, active-status check), builds the `/auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout` endpoints, OTP verification flow, and the fine-grained permission-code checking beyond the role-only stub in `dependencies.py`.

Say **"approved, proceed to Module 8"**, or flag scaffold changes first.
